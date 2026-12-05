"""실제 명령 인코딩과 즉시값 경계. 기대값은 PDF 표의 funct/opcode 로 테스트 쪽에서 따로 만든다."""

import pytest

from helpers import word, words, errors, R, I, U

# PDF 6쪽 R-type 표
R_TABLE = {
    'add': (0b0000000, 0b000), 'sub': (0b0100000, 0b000), 'sll': (0b0000000, 0b001),
    'slt': (0b0000000, 0b010), 'sltu': (0b0000000, 0b011), 'xor': (0b0000000, 0b100),
    'srl': (0b0000000, 0b101), 'sra': (0b0100000, 0b101), 'or': (0b0000000, 0b110),
    'and': (0b0000000, 0b111), 'mul': (0b0000001, 0b000), 'mulh': (0b0000001, 0b001),
    'mulhsu': (0b0000001, 0b010), 'mulhu': (0b0000001, 0b011), 'div': (0b0000001, 0b100),
    'divu': (0b0000001, 0b101), 'rem': (0b0000001, 0b110), 'remu': (0b0000001, 0b111),
}


@pytest.mark.parametrize('m', sorted(R_TABLE))
def test_r_type(m):
    f7, f3 = R_TABLE[m]
    assert word('%s t0, a0, a1' % m) == R(f7, 11, 10, f3, 5)
    assert word('%s x31, x1, x30' % m) == R(f7, 30, 1, f3, 31)


def test_r_type_pdf_syntax_examples():
    # PDF 6쪽 문법 예
    assert word('add t0, a0, a1') == 0x00B502B3
    assert word('mul s1, s1, t2') == R(1, 7, 9, 0, 9)
    assert word('remu a0, a0, a2') == R(1, 12, 10, 0b111, 10)


I_ARITH = {'addi': 0b000, 'slti': 0b010, 'sltiu': 0b011, 'xori': 0b100, 'ori': 0b110,
           'andi': 0b111}


@pytest.mark.parametrize('m', sorted(I_ARITH))
@pytest.mark.parametrize('imm', [-2048, -1, 0, 1, 2047])
def test_i_arith_bounds_ok(m, imm):
    assert word('%s t0, t1, %d' % (m, imm)) == I(imm, 6, I_ARITH[m], 5, 0b0010011)


@pytest.mark.parametrize('m', sorted(I_ARITH))
@pytest.mark.parametrize('imm', ['-2049', '2048', '5000', '0xFFF'])
def test_i_arith_out_of_range(m, imm):
    # andi/ori/xori/sltiu 도 부호 있는 12비트. andi t0,t0,0xFFF 는 오류
    errs = errors('%s t0, t0, %s' % (m, imm))
    assert '범위' in errs[0]


def test_andi_minus_one_ok():
    assert word('andi t0, t0, -1') == I(-1, 5, 0b111, 5, 0b0010011)


@pytest.mark.parametrize('m,f7,f3', [('slli', 0, 0b001), ('srli', 0, 0b101),
                                     ('srai', 0b0100000, 0b101)])
@pytest.mark.parametrize('sh', [0, 1, 31])
def test_shift_ok(m, f7, f3, sh):
    assert word('%s t0, t1, %d' % (m, sh)) == I((f7 << 5) | sh, 6, f3, 5, 0b0010011)


def test_srai_upper_bits():
    # imm[11:5] = 0100000
    assert word('srai t0, t0, 3') == 0x4032D293


@pytest.mark.parametrize('m', ['slli', 'srli', 'srai'])
@pytest.mark.parametrize('sh', [32, -1])
def test_shift_out_of_range(m, sh):
    assert 'shamt' in errors('%s t0, t0, %d' % (m, sh))[0]


LOADS = {'lb': 0b000, 'lh': 0b001, 'lw': 0b010, 'lbu': 0b100, 'lhu': 0b101}


@pytest.mark.parametrize('m', sorted(LOADS))
@pytest.mark.parametrize('imm', [-2048, 0, 12, 2047])
def test_loads(m, imm):
    assert word('%s t0, %d(sp)' % (m, imm)) == I(imm, 2, LOADS[m], 5, 0b0000011)


@pytest.mark.parametrize('src', ['lw t0, 4096(sp)', 'lw t0, 2048(sp)', 'lw t0, -2049(sp)',
                                 'sw t0, 2048(sp)', 'jalr ra, 2048(t0)'])
def test_mem_offset_out_of_range(src):
    assert '범위' in errors(src)[0]


def test_jalr():
    assert word('jalr x0, 0(ra)') == 0x00008067
    assert word('jalr ra, -4(t0)') == I(-4, 5, 0, 1, 0b1100111)


S_TABLE = {'sb': 0b000, 'sh': 0b001, 'sw': 0b010}


def S(imm, rs2, rs1, f3):
    return (((imm >> 5) & 0x7F) << 25) | (rs2 << 20) | (rs1 << 15) | (f3 << 12) \
        | ((imm & 0x1F) << 7) | 0b0100011


@pytest.mark.parametrize('m', sorted(S_TABLE))
@pytest.mark.parametrize('imm', [-2048, -1, 0, 8, 31, 32, 2047])
def test_stores(m, imm):
    assert word('%s t0, %d(sp)' % (m, imm)) == S(imm, 5, 2, S_TABLE[m])


B_TABLE = {'beq': 0b000, 'bne': 0b001, 'blt': 0b100, 'bge': 0b101, 'bltu': 0b110,
           'bgeu': 0b111}


def B(imm, rs2, rs1, f3):
    imm &= 0x1FFF
    return (((imm >> 12) & 1) << 31) | (((imm >> 5) & 0x3F) << 25) | (rs2 << 20) \
        | (rs1 << 15) | (f3 << 12) | (((imm >> 1) & 0xF) << 8) | (((imm >> 11) & 1) << 7) \
        | 0b1100011


@pytest.mark.parametrize('m', sorted(B_TABLE))
@pytest.mark.parametrize('off', [-4096, -2, 0, 2, 8, 2046, 2048, 4094])
def test_branch_offsets(m, off):
    assert word('%s a0, a1, %d' % (m, off)) == B(off, 11, 10, B_TABLE[m])


def test_branch_known_values():
    assert word('beq x0, x0, -4096') == 0x80000063
    assert word('beq x0, x0, 4094') == 0x7E000FE3


@pytest.mark.parametrize('off', [4096, 4095, -4098, 3, -1, 10000])
def test_branch_offset_errors(off):
    # 범위 -4096..4094, 짝수
    errors('beq a0, a1, %d' % off)


def test_branch_label_forward_backward():
    w = words('top: nop\n'
              'beq a0, a1, top\n'      # 0x10004 -> 0x10000 : -4
              'bne a0, a1, fwd\n'      # 0x10008 -> 0x10010 : +8
              'nop\n'
              'fwd: nop\n')
    assert w[1] == B(-4, 11, 10, 0)
    assert w[2] == B(8, 11, 10, 1)


def test_branch_label_far_limit():
    # 라벨까지 정확히 4094 바이트 앞이면 되고, 4096 이면 오류
    ok = 'beq a0, a1, L\n.space 4090\nL: nop\n'
    assert words(ok)[0] == B(4094, 11, 10, 0)
    errors('beq a0, a1, L\n.space 4092\nL: nop\n')
    # 뒤로 -4096 은 되고 -4098 은 오류
    back = 'L: nop\n.space 4092\nbeq a0, a1, L\n'
    errors('L: nop\n.space 4094\nbeq a0, a1, L\n')
    from helpers import asm
    r = asm(back)
    assert r.word_at(0x10000 + 4096) == B(-4096, 11, 10, 0)


def J(imm, rd):
    imm &= 0x1FFFFF
    return (((imm >> 20) & 1) << 31) | (((imm >> 1) & 0x3FF) << 21) \
        | (((imm >> 11) & 1) << 20) | (((imm >> 12) & 0xFF) << 12) | (rd << 7) | 0b1101111


@pytest.mark.parametrize('off', [-1048576, -2, 0, 4, 2048, 1048574])
def test_jal_offsets(off):
    assert word('jal ra, %d' % off) == J(off, 1)
    assert word('jal x0, %d' % off) == J(off, 0)


def test_jal_known_values():
    assert word('jal x0, -1048576') == 0x8000006F
    assert word('jal x0, 1048574') == 0x7FFFF06F


@pytest.mark.parametrize('off', [1048576, -1048578, 3, 1048575])
def test_jal_offset_errors(off):
    errors('jal ra, %d' % off)


def test_jal_label():
    w = words('f: nop\njal ra, f\njal x0, g\ng: nop')
    assert w[1] == J(-4, 1)
    assert w[2] == J(4, 0)


@pytest.mark.parametrize('m,op', [('lui', 0b0110111), ('auipc', 0b0010111)])
@pytest.mark.parametrize('imm', [0, 1, 0xFF200, 0xFFFFF])
def test_u_type(m, op, imm):
    assert word('%s t0, %d' % (m, imm)) == U(imm, 5, op)


@pytest.mark.parametrize('m', ['lui', 'auipc'])
@pytest.mark.parametrize('imm', ['0x100000', '-1'])
def test_u_type_out_of_range(m, imm):
    assert 'imm20' in errors('%s t0, %s' % (m, imm))[0]


def test_u_type_pdf_example():
    # PDF 9쪽: lui t0, 0xFF200 -> t0 = 0xFF200000
    assert word('lui t0, 0xFF200') == 0xFF2002B7
    assert word('auipc t1, 0') == 0x00000317


CSR_NAMES = {'mstatus': 0x300, 'mie': 0x304, 'mtvec': 0x305, 'mscratch': 0x340,
             'mepc': 0x341, 'mcause': 0x342, 'mtval': 0x343, 'mip': 0x344,
             'mhartid': 0xF14}


@pytest.mark.parametrize('name', sorted(CSR_NAMES))
def test_csr_names(name):
    n = CSR_NAMES[name]
    assert word('csrrs t0, %s, x0' % name) == I(n, 0, 0b010, 5, 0b1110011)
    assert word('csrrs t0, %s, x0' % name) == word('csrrs t0, %d, x0' % n)


@pytest.mark.parametrize('m,f3', [('csrrw', 0b001), ('csrrs', 0b010), ('csrrc', 0b011)])
def test_csr_reg(m, f3):
    assert word('%s t0, mstatus, t1' % m) == I(0x300, 6, f3, 5, 0b1110011)


@pytest.mark.parametrize('m,f3', [('csrrwi', 0b101), ('csrrsi', 0b110), ('csrrci', 0b111)])
@pytest.mark.parametrize('u', [0, 8, 31])
def test_csr_imm(m, f3, u):
    assert word('%s t0, mie, %d' % (m, u)) == I(0x304, u, f3, 5, 0b1110011)


def test_csr_pdf_examples():
    # PDF 10쪽
    assert word('csrrw x0, mtvec, t0') == 0x30529073
    assert word('csrrsi x0, mstatus, 8') == 0x30046073


@pytest.mark.parametrize('src', ['csrrw t0, 0x1000, t1', 'csrrw t0, -1, t1',
                                 'csrrwi t0, mie, 32', 'csrrsi t0, mie, -1',
                                 'csrrw t0, nosuchcsr, t1'])
def test_csr_errors(src):
    errors(src)


def test_csr_number_max():
    assert word('csrrw t0, 0xFFF, t1') == I(0xFFF, 6, 0b001, 5, 0b1110011)


@pytest.mark.parametrize('src', ['fence iorw, iorw', 'fence rw, w', 'ecall x0', 'mret 1'])
def test_fixed_with_operands_error(src):
    errors(src)


def test_results_are_32bit():
    # 음수 즉시값이 섞여도 워드는 0..2^32-1, 리틀엔디안
    from helpers import asm
    r = asm('addi t0, t0, -1')
    assert r.bin == bytes([0x93, 0x82, 0xF2, 0xFF])


def test_branch_target_label_expression_is_absolute():
    # 라벨이 섞인 수식은 절대주소로 보고 PC 를 뺀다: L+4 = 0x1000C, PC 0x10000 -> +12
    w = words('beq a0, a1, L + 4\nnop\nL: nop\nnop')
    assert w[0] == B(12, 11, 10, 0)
    assert words('j L - 4\nL: nop')[0] == J(0, 0)


def test_branch_target_equ_only_is_relative():
    # 숫자와 .equ 상수로만 된 대상은 PC 상대 오프셋 (docs/동작.md 에 적은 결정)
    assert word('.equ OFF, 8\nbeq a0, a1, OFF') == 0x00B50463
    assert word('.equ OFF, 8\njal ra, OFF') == J(8, 1)


def test_pass1_pass2_size_mismatch_is_internal_error(monkeypatch):
    # Pass 1 에서 정한 크기와 Pass 2 에서 나온 워드 수가 다르면 assert 로 멈춘다
    import rvasm
    monkeypatch.setattr(rvasm.Assembler, 'encode', lambda self, it: [0, 0])
    with pytest.raises(AssertionError, match='Pass 1'):
        rvasm.assemble('nop')
