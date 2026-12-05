"""테스트 공용 함수."""

import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import rvasm  # noqa: E402

BASE = 0x00010000


def asm(src, filename='t.s'):
    """오류 없이 어셈블되어야 하는 소스."""
    r = rvasm.assemble(src, filename)
    assert r.ok, r.errors
    return r


def words(src):
    """text 영역의 32비트 워드 목록."""
    r = asm(src)
    return r.words(BASE, r.text_size // 4)


def word(src):
    w = words(src)
    assert len(w) == 1, ['%08X' % x for x in w]
    return w[0]


def errors(src, filename='t.s'):
    """오류가 나야 하는 소스. 오류 문자열 목록을 돌려준다."""
    r = rvasm.assemble(src, filename)
    assert not r.ok, '오류가 나야 하는데 통과했다'
    assert r.bin is None
    return r.errors


def sym(r, name):
    return r.symbols[name].value


def data_bytes(r, addr, n):
    off = addr - BASE
    return r.bin[off:off + n]


# 테스트 쪽에서 따로 만든 비트 배치 (PDF 5쪽 그림 기준)
def R(f7, rs2, rs1, f3, rd, op=0b0110011):
    return (f7 << 25) | (rs2 << 20) | (rs1 << 15) | (f3 << 12) | (rd << 7) | op


def I(imm, rs1, f3, rd, op):
    return ((imm & 0xFFF) << 20) | (rs1 << 15) | (f3 << 12) | (rd << 7) | op


def U(imm20, rd, op):
    return (imm20 << 12) | (rd << 7) | op
