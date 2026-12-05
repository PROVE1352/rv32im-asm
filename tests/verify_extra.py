"""7개 항목 밖에서 PDF 표와 대조한 것들."""

import pytest

from verify_common import BASE, asm_ok, llvm_mc, rvasm


def test_equ_forward_in_imm_and_offset():
    # PDF 13쪽: 즉시값 자리와 imm(rs1) 의 imm 자리에 .equ 이름 (뒤에서 정의돼도 Pass 2 에서 채움)
    r = asm_ok(' addi t0, t0, K\n lw t1, K(sp)\n .equ K, 12\n')
    assert r.words() == llvm_mc(['addi t0, t0, 12', 'lw t1, 12(sp)'])


def test_equ_before_li_small_is_one_insn():
    assert asm_ok(' .equ K, 5\n li a0, K\n').words() == llvm_mc(['addi a0, x0, 5'])


def test_label_rules():
    # 영문자·숫자·_·. , 숫자로 시작 불가
    asm_ok('.L1: nop\n j .L1\n')
    for bad in ('1abc: nop\n', 'a-b: nop\n'):
        assert not rvasm.assemble(bad, 'v.s').ok
    # 라벨과 .equ 이름 충돌은 중복
    assert not rvasm.assemble(' .equ A, 1\nA: nop\n', 'v.s').ok


def test_fence_args_rejected_and_fixed_ops():
    assert not rvasm.assemble(' fence rw, rw\n', 'v.s').ok
    assert not rvasm.assemble(' ecall x0\n', 'v.s').ok


def test_repeated_data_sections_concatenate():
    r = asm_ok(' .data\na: .byte 1\n .text\n nop\n .data\nb: .byte 2\n')
    assert r.symbols['a'].value == 0x10010 and r.symbols['b'].value == 0x10011
    assert r.bin[0x10:] == b'\x01\x02'


def test_text_align_pads_zero():
    r = asm_ok(' nop\n .align 3\nX: nop\n')
    assert r.symbols['X'].value == BASE + 8 and r.bin[4:8] == b'\0' * 4


@pytest.mark.xfail(strict=False, reason='판단이 갈림: 숫자 상수인 .equ 를 분기 목표로 쓰면 오프셋, '
                                         '같은 값의 미리 정의 심볼 TEXT_START 는 주소로 처리')
def test_equ_branch_target_consistent_with_predefined():
    a = asm_ok(' nop\n .equ T, 0x10000\n j T\n').words()[1]
    b = asm_ok(' nop\n j TEXT_START\n').words()[1]
    assert a == b, ('%08X' % a, '%08X' % b)
