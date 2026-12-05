"""오류 처리. 오류가 나면 .bin 을 만들지 않고, 전에 있던 .bin 도 지워야 한다."""

import re
import subprocess
import sys

import pytest

import rvasm
from helpers import ROOT

ERROR_CASES = [
    # (이름, 소스, 오류 줄, 메시지에 들어 있어야 하는 말)
    ('미정의 라벨', 'nop\nj nowhere', 2, '정의되지 않은'),
    ('미정의 심볼 li', 'li t0, NOPE', 1, '정의되지 않은'),
    ('미정의 심볼 .word', '.data\n.word nope', 2, '정의되지 않은'),
    ('중복 라벨', 'loop: nop\nloop: nop', 2, '중복'),
    ('즉시값 범위 addi', 'addi t0, t0, 5000', 1, '범위'),
    ('즉시값 범위 andi', 'andi t0, t0, 0xFFF', 1, '범위'),
    ('오프셋 범위 lw', 'lw t0, 4096(sp)', 1, '범위'),
    ('shamt 범위', 'slli t0, t0, 32', 1, 'shamt'),
    ('분기 거리 초과', 'beq a0, a1, far\n.space 5000\nfar: nop', 1, '거리'),
    ('분기 홀수', 'beq a0, a1, 3', 1, '홀수'),
    ('jal 거리 초과', 'jal ra, 1048576', 1, '거리'),
    ('잘못된 레지스터 x32', 'lw x32, 0(sp)', 1, '레지스터'),
    ('피연산자 개수', 'add t0, t1', 1, '피연산자'),
    ('피연산자 개수 많음', 'addi t0, t1, 1, 2', 1, '피연산자'),
    ('알 수 없는 명령', 'fadd.s f0, f1, f2', 1, '알 수 없는 명령'),
    ('알 수 없는 지시어', '.section .text', 1, '지원하지 않는 지시어'),
    ('.rodata', '.rodata', 1, '지원하지 않는 지시어'),
    ('.bss 안 .word', '.bss\nx: .word 1', 2, '.bss'),
    ('.equ 재정의', '.equ A, 1\n.equ A, 2', 2, '중복'),
    ('li 32비트 초과', 'li t0, 0x100000000', 1, '32비트'),
    ('fence 인자', 'fence iorw, iorw', 1, 'fence'),
    ('lui 범위', 'lui t0, 0x100000', 1, 'imm20'),
]


@pytest.mark.parametrize('name,src,line,word', ERROR_CASES, ids=[c[0] for c in ERROR_CASES])
def test_error_reported_and_no_bin(tmp_path, capsys, name, src, line, word):
    p = tmp_path / 't.s'
    p.write_text(src + '\n', encoding='utf-8')
    stale = tmp_path / 't.bin'
    stale.write_bytes(b'old')                      # 이전 실행에서 남은 .bin
    assert rvasm.main([str(p)]) == 1
    assert not stale.exists()
    err = capsys.readouterr().err
    first = err.splitlines()[0]
    assert first.startswith('%s:%d: ' % (p, line)), err
    assert word in first, err


def test_all_errors_reported_not_just_first(tmp_path, capsys):
    src = ('nop\n'
           'addi t0, t0, 5000\n'      # 2
           'add t0, t1\n'             # 3
           'nop\n'
           'j nowhere\n'              # 5
           'fadd.s f0, f1, f2\n'      # 6
           'lw x32, 0(sp)\n')         # 7
    p = tmp_path / 'm.s'
    p.write_text(src, encoding='utf-8')
    assert rvasm.main([str(p)]) == 1
    lines = capsys.readouterr().err.splitlines()
    nums = [int(re.match(r'.*:(\d+): ', l).group(1)) for l in lines]
    assert nums == [2, 3, 5, 6, 7]
    assert not (tmp_path / 'm.bin').exists()


def test_errors_in_assemble_api():
    r = rvasm.assemble('addi t0, t0, 5000\nbeq a0, a1, 3\n', 'x.s')
    assert r.bin is None
    assert len(r.errors) == 2
    assert r.errors[0].startswith('x.s:1: ')
    assert r.errors[1].startswith('x.s:2: ')


def run_cli(path):
    return subprocess.run([sys.executable, str(ROOT / 'rvasm.py'), str(path)],
                          capture_output=True, text=True)


def test_cli_error_exit_code_and_format(tmp_path):
    p = tmp_path / 'bad.s'
    p.write_text('nop\nadd t0, t1\n', encoding='utf-8')
    (tmp_path / 'bad.bin').write_bytes(b'old')
    proc = run_cli(p)
    assert proc.returncode == 1
    assert re.fullmatch(r'.*bad\.s:2: [^\n]+\n', proc.stderr)
    assert not (tmp_path / 'bad.bin').exists()


def test_cli_success_writes_bin_and_lst(tmp_path):
    p = tmp_path / 'ok.s'
    p.write_text('sw t0, 8(sp)\n', encoding='utf-8')
    proc = run_cli(p)
    assert proc.returncode == 0, proc.stderr
    assert proc.stderr == ''
    assert (tmp_path / 'ok.bin').read_bytes() == bytes.fromhex('23245100')
    assert (tmp_path / 'ok.lst').exists()


def test_cli_warning_exit_code_zero(tmp_path):
    p = tmp_path / 'w.s'
    p.write_text('.data\n.byte 1\n.half 2\n', encoding='utf-8')
    proc = run_cli(p)
    assert proc.returncode == 0
    assert re.fullmatch(r'.*w\.s:3: 경고: [^\n]+\n', proc.stderr)
    assert (tmp_path / 'w.bin').read_bytes() == bytes([1, 2, 0])
