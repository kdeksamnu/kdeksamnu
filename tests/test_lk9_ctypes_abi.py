#!/usr/bin/env python3
"""
[Σ-7] MLAOS-Prime C11 LK9 VM ABI, CRC32 & /mlaos_manifold Seqlock Verification Suite
Audits libmlaos_lk9_vm.dylib on Apple Silicon ARM64 under Lex E & AUD-010 constraints.
"""

import ctypes
import mmap
import os
from pathlib import Path
import struct
import zlib

import pytest

DYLIB_PATH = Path("/Users/kennethdallmier/MLAOSMAIN/code/mlaos_epoch_lex_i/libmlaos_lk9_vm.dylib")

LK9_MAGIC = 0x4C4B3956      # "LK9V"
LK9_VERSION = 1
MANIFOLD_MAGIC = 0x4D4C3834 # "ML84"
SHM_SIZE = 3168             # Header (96 bytes) + 64 ring slots * 48 bytes

OP_DIE_ROLL = 0x01
OP_MOD_CLOCK = 0x02
OP_OBJ_COUNT = 0x03
OP_SWAP_STATE = 0x04

FDE9_VERIFIED_TRUE = 0x01
FDE9_NEITHER = 0x03
FDE9_TOLERATED_GLUT = 0x07

DIR_AWAY = 1
DIR_LEFT = 3


class LK9InstructionFrame(ctypes.Structure):
    _pack_ = 1
    _fields_ = [
        ("magic", ctypes.c_uint32),
        ("version", ctypes.c_uint16),
        ("opcode", ctypes.c_uint16),
        ("arg0", ctypes.c_int32),
        ("arg1", ctypes.c_int32),
        ("arg2", ctypes.c_int32),
        ("arg3", ctypes.c_uint32),
        ("crc32", ctypes.c_uint32),
    ]


class LK9VMOutput(ctypes.Structure):
    _fields_ = [
        ("result", ctypes.c_int32),
        ("epistemic_state", ctypes.c_int32),
        ("status_code", ctypes.c_int32),
    ]


def build_signed_frame(opcode: int, arg0: int = 0, arg1: int = 0, arg2: int = 0, arg3: int = 0) -> LK9InstructionFrame:
    frame = LK9InstructionFrame(
        magic=LK9_MAGIC,
        version=LK9_VERSION,
        opcode=opcode,
        arg0=arg0,
        arg1=arg1,
        arg2=arg2,
        arg3=arg3 & 0xFFFFFFFF,
        crc32=0,
    )
    payload = bytes(frame)[:24]
    frame.crc32 = zlib.crc32(payload) & 0xFFFFFFFF
    return frame


def read_darwin_manifold() -> dict | None:
    """Reads header from Darwin POSIX shm '/mlaos_manifold' or '/tmp/mlaos_manifold.shm'."""
    libc = ctypes.CDLL("libc.dylib")
    libc.shm_open.argtypes = [ctypes.c_char_p, ctypes.c_int, ctypes.c_uint16]
    libc.shm_open.restype = ctypes.c_int

    fd = libc.shm_open(b"/mlaos_manifold", os.O_RDONLY, 0o666)
    if fd < 0:
        fallback = Path("/tmp/mlaos_manifold.shm")
        if not fallback.exists():
            return None
        fd = os.open(str(fallback), os.O_RDONLY)

    try:
        buf = mmap.mmap(fd, SHM_SIZE, mmap.MAP_SHARED, mmap.PROT_READ)
        try:
            magic, ver, seq, w_idx, hz, dphi, pred, fde9, spec, op, res, raw_lbl = struct.unpack_from(
                "<IIQQdddIIIi32s", buf, 0
            )
            label = raw_lbl.split(b"\x00", 1)[0].decode("utf-8", errors="replace")
            return {
                "magic": magic,
                "version": ver,
                "seq": seq,
                "write_idx": w_idx,
                "clock_hz": hz,
                "dphi_dt": dphi,
                "phi_red": pred,
                "fde9_state": fde9,
                "spectral_id": spec,
                "last_opcode": op,
                "last_result": res,
                "label": label,
            }
        finally:
            buf.close()
    finally:
        os.close(fd)


@pytest.fixture(scope="module")
def lk9_lib():
    if not DYLIB_PATH.exists():
        pytest.skip(f"Compiled Mach-O dylib not found at {DYLIB_PATH}")
    lib = ctypes.CDLL(str(DYLIB_PATH))
    lib.mlaos_lk9_eval_frame.argtypes = [ctypes.POINTER(LK9InstructionFrame)]
    lib.mlaos_lk9_eval_frame.restype = LK9VMOutput
    return lib


def test_struct_abi_layout_and_size():
    """Verify exact 28-byte packed struct layout matching C11 #pragma pack(push, 1)."""
    assert ctypes.sizeof(LK9InstructionFrame) == 28
    assert LK9InstructionFrame.magic.offset == 0
    assert LK9InstructionFrame.version.offset == 4
    assert LK9InstructionFrame.opcode.offset == 6
    assert LK9InstructionFrame.arg0.offset == 8
    assert LK9InstructionFrame.arg1.offset == 12
    assert LK9InstructionFrame.arg2.offset == 16
    assert LK9InstructionFrame.arg3.offset == 20
    assert LK9InstructionFrame.crc32.offset == 24
    assert ctypes.sizeof(LK9VMOutput) == 12


def test_crc32_tamper_rejection(lk9_lib):
    """Any single-bit mutation after CRC32 signing must return status_code == -1."""
    before_shm = read_darwin_manifold()
    frame = build_signed_frame(OP_MOD_CLOCK, 10, 5, 13, 0)

    # Flip 1 bit in arg1 (+5 -> +4) without recomputing crc32
    frame.arg1 ^= 0x01
    out = lk9_lib.mlaos_lk9_eval_frame(ctypes.byref(frame))
    assert out.status_code == -1

    # Ensure rejected frame did not advance /mlaos_manifold write_idx
    after_shm = read_darwin_manifold()
    if before_shm and after_shm:
        assert after_shm["write_idx"] == before_shm["write_idx"]


def test_bad_magic_and_version_rejection(lk9_lib):
    """Corrupted magic header or unsupported version must return status_code == -2."""
    bad_magic = build_signed_frame(OP_OBJ_COUNT, 10, 2, 0, 0)
    bad_magic.magic = 0xDEADBEEF
    out_m = lk9_lib.mlaos_lk9_eval_frame(ctypes.byref(bad_magic))
    assert out_m.status_code == -2

    bad_ver = build_signed_frame(OP_OBJ_COUNT, 10, 2, 0, 0)
    bad_ver.version = 99
    out_v = lk9_lib.mlaos_lk9_eval_frame(ctypes.byref(bad_ver))
    assert out_v.status_code == -2


@pytest.mark.parametrize(
    "opcode,args,expected_res,expected_fde9",
    [
        (OP_DIE_ROLL, (4, 2, 0, (DIR_LEFT << 2) | DIR_AWAY), 1, FDE9_VERIFIED_TRUE),
        (OP_DIE_ROLL, (4, 2, 4, (DIR_LEFT << 2) | DIR_AWAY), 1, FDE9_TOLERATED_GLUT),
        (OP_MOD_CLOCK, (10, 5, 12, 0), 3, FDE9_VERIFIED_TRUE),
        (OP_MOD_CLOCK, (10, 5, 13, 0), 2, FDE9_TOLERATED_GLUT),
        (OP_OBJ_COUNT, (11, 0, 1, 0), 10, FDE9_TOLERATED_GLUT),
        (OP_SWAP_STATE, (0x01, 0x02, 0x01, 0), 0, FDE9_TOLERATED_GLUT),
    ],
)
def test_cut_free_lk9_reducers_and_fde9_states(lk9_lib, opcode, args, expected_res, expected_fde9):
    """Verify deterministic results and FDE9 lattice classifications across all 4 opcodes."""
    frame = build_signed_frame(opcode, *args)
    out = lk9_lib.mlaos_lk9_eval_frame(ctypes.byref(frame))
    assert out.status_code == 0
    assert out.result == expected_res
    assert out.epistemic_state == expected_fde9


def test_manifold_shm_seqlock_and_aud010_clamps(lk9_lib):
    """Verify /mlaos_manifold updates atomically with even seq, phi_red <= 0.02, and label <= 30 chars."""
    before = read_darwin_manifold()
    prev_seq = before["seq"] if before else 0
    prev_idx = before["write_idx"] if before else 0

    frame = build_signed_frame(OP_MOD_CLOCK, 10, 5, 13, 0)
    out = lk9_lib.mlaos_lk9_eval_frame(ctypes.byref(frame))
    assert out.status_code == 0

    after = read_darwin_manifold()
    assert after is not None, "/mlaos_manifold POSIX shared memory was not created by dylib"
    assert after["magic"] == MANIFOLD_MAGIC
    assert after["seq"] % 2 == 0, f"Seqlock left in odd/dirty write state: seq={after['seq']}"
    assert after["seq"] >= prev_seq + 2
    assert after["write_idx"] == prev_idx + 1
    assert after["clock_hz"] == pytest.approx(84.0)
    assert after["fde9_state"] == FDE9_TOLERATED_GLUT
    assert after["last_opcode"] == OP_MOD_CLOCK
    assert after["last_result"] == 2
    assert 0.0 <= after["phi_red"] <= 0.02, f"AUD-010 red strain exceeded 0.02: {after['phi_red']}"
    assert len(after["label"]) <= 30, f"AUD-010 label exceeded 30 chars: {after['label']!r}"
