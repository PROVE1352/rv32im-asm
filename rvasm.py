#!/usr/bin/env python3
"""RV32IM 어셈블러 (단일 파일, 표준 라이브러리만 사용).

사용법: python3 rvasm.py prog.s   ->  prog.bin, prog.lst

다른 코드에서 import 해서 쓸 때는 assemble(text, filename) 을 부른다.
"""

import os
import re
import struct
import sys

TEXT_START = 0x00010000
STACK_TOP = 0x00040000

PREDEFINED = ('TEXT_START', '_data_start', '_bss_start', '_bss_end', '_stack_top')

# ---------------------------------------------------------------------------
# 레지스터, CSR
# ---------------------------------------------------------------------------

REGS = {}
for _i in range(32):
    REGS['x%d' % _i] = _i
for _i, _n in enumerate(['zero', 'ra', 'sp', 'gp', 'tp', 't0', 't1', 't2',
                         's0', 's1', 'a0', 'a1', 'a2', 'a3', 'a4', 'a5',
                         'a6', 'a7', 's2', 's3', 's4', 's5', 's6', 's7',
                         's8', 's9', 's10', 's11', 't3', 't4', 't5', 't6']):
    REGS[_n] = _i
REGS['fp'] = 8

CSRS = {
    'mstatus': 0x300, 'mie': 0x304, 'mtvec': 0x305, 'mscratch': 0x340,
    'mepc': 0x341, 'mcause': 0x342, 'mtval': 0x343, 'mip': 0x344,
    'mhartid': 0xF14,
}

# ---------------------------------------------------------------------------
# 명령 표 (실제 명령 56개)
# ---------------------------------------------------------------------------

OP_R = 0b0110011
OP_IMM = 0b0010011
OP_LOAD = 0b0000011
OP_STORE = 0b0100011
OP_BRANCH = 0b1100011
OP_JALR = 0b1100111
OP_JAL = 0b1101111
OP_LUI = 0b0110111
OP_AUIPC = 0b0010111
OP_SYSTEM = 0b1110011
OP_FENCE = 0b0001111

R_TYPE = {  # 이름: (funct7, funct3)
    'add': (0b0000000, 0b000), 'sub': (0b0100000, 0b000),
    'sll': (0b0000000, 0b001), 'slt': (0b0000000, 0b010),
    'sltu': (0b0000000, 0b011), 'xor': (0b0000000, 0b100),
    'srl': (0b0000000, 0b101), 'sra': (0b0100000, 0b101),
    'or': (0b0000000, 0b110), 'and': (0b0000000, 0b111),
    'mul': (0b0000001, 0b000), 'mulh': (0b0000001, 0b001),
    'mulhsu': (0b0000001, 0b010), 'mulhu': (0b0000001, 0b011),
    'div': (0b0000001, 0b100), 'divu': (0b0000001, 0b101),
    'rem': (0b0000001, 0b110), 'remu': (0b0000001, 0b111),
}
I_ARITH = {'addi': 0b000, 'slti': 0b010, 'sltiu': 0b011,
           'xori': 0b100, 'ori': 0b110, 'andi': 0b111}
I_SHIFT = {'slli': (0b0000000, 0b001), 'srli': (0b0000000, 0b101),
           'srai': (0b0100000, 0b101)}
LOADS = {'lb': 0b000, 'lh': 0b001, 'lw': 0b010, 'lbu': 0b100, 'lhu': 0b101}
STORES = {'sb': 0b000, 'sh': 0b001, 'sw': 0b010}
BRANCHES = {'beq': 0b000, 'bne': 0b001, 'blt': 0b100, 'bge': 0b101,
            'bltu': 0b110, 'bgeu': 0b111}
CSR_REG = {'csrrw': 0b001, 'csrrs': 0b010, 'csrrc': 0b011}
CSR_IMM = {'csrrwi': 0b101, 'csrrsi': 0b110, 'csrrci': 0b111}
FIXED = {'ecall': 0x00000073, 'ebreak': 0x00100073, 'fence': 0x0FF0000F,
         'mret': 0x30200073, 'wfi': 0x10500073}

REAL_INSTRUCTIONS = (list(R_TYPE) + list(I_ARITH) + list(I_SHIFT) + list(LOADS)
                     + ['jalr'] + list(STORES) + list(BRANCHES)
                     + ['lui', 'auipc', 'jal'] + ['ecall', 'ebreak', 'fence']
                     + list(CSR_REG) + list(CSR_IMM) + ['mret', 'wfi'])

PSEUDO_SIZE = {
    'la': 8, 'mv': 4, 'nop': 4, 'not': 4, 'neg': 4, 'j': 4, 'jr': 4,
    'call': 4, 'ret': 4, 'beqz': 4, 'bnez': 4, 'bgt': 4, 'ble': 4,
    'bgtu': 4, 'bleu': 4, 'csrr': 4, 'csrw': 4, 'csrsi': 4, 'csrci': 4,
    # 표에는 없지만 예제에 나와서 넣은 것 (docs/범위.md)
    'csrs': 4, 'csrc': 4, 'bgtz': 4, 'bltz': 4, 'blez': 4, 'bgez': 4,
}  # li 는 따로 정한다

DIRECTIVES = ('.text', '.data', '.bss', '.globl', '.global', '.equ',
              '.byte', '.half', '.word', '.ascii', '.asciz', '.space', '.align')
VALUE_DIRECTIVES = ('.byte', '.half', '.word', '.ascii', '.asciz')

IDENT_RE = re.compile(r'[A-Za-z_.][A-Za-z0-9_.]*')
LABEL_RE = re.compile(r'\s*([A-Za-z_.][A-Za-z0-9_.]*):')


class AsmError(Exception):
    """한 줄 안에서 난 오류. 줄 번호는 잡는 쪽에서 붙인다."""


class NotYet(Exception):
    """Pass 1 시점에는 아직 값을 알 수 없는 심볼."""


# ---------------------------------------------------------------------------
# 줄 스캐너
# ---------------------------------------------------------------------------

def _skip_quoted(s, i):
    """s[i] 가 따옴표일 때, 닫는 따옴표 다음 위치를 돌려준다."""
    q = s[i]
    j = i + 1
    while j < len(s):
        c = s[j]
        if c == '\\':
            j += 2
            continue
        if c == q:
            return j + 1
        j += 1
    raise AsmError('따옴표가 닫히지 않았다')


def strip_comment(s):
    i = 0
    while i < len(s):
        c = s[i]
        if c == '"' or c == "'":
            i = _skip_quoted(s, i)
            continue
        if c == '#':
            return s[:i]
        i += 1
    return s


def split_operands(s):
    """쉼표로 나누되 따옴표 안의 쉼표는 건너뛴다."""
    s = s.strip()
    if not s:
        return []
    parts = []
    start = 0
    i = 0
    while i < len(s):
        c = s[i]
        if c == '"' or c == "'":
            i = _skip_quoted(s, i)
            continue
        if c == ',':
            parts.append(s[start:i].strip())
            start = i + 1
        i += 1
    parts.append(s[start:].strip())
    for p in parts:
        if p == '':
            raise AsmError('빈 피연산자가 있다 (쉼표 확인)')
    return parts


def scan_line(raw):
    """한 줄을 (라벨 목록, 명령/지시어, 피연산자 목록) 으로 나눈다."""
    s = strip_comment(raw)
    labels = []
    while True:
        m = LABEL_RE.match(s)
        if not m:
            break
        labels.append(m.group(1))
        s = s[m.end():]
    s = s.strip()
    if not s:
        return labels, None, []
    m = re.match(r'(\S+)\s*(.*)$', s)
    mnem = m.group(1)
    ops = split_operands(m.group(2))
    return labels, mnem, ops


# ---------------------------------------------------------------------------
# 문자열, 문자 상수
# ---------------------------------------------------------------------------

ESCAPES = {'n': 10, 't': 9, '0': 0, '\\': 92, '"': 34, "'": 39, 'r': 13, 'b': 8}


def parse_escaped(body):
    out = bytearray()
    i = 0
    while i < len(body):
        c = body[i]
        if c == '\\':
            if i + 1 >= len(body):
                raise AsmError('문자열 끝에 \\ 만 있다')
            e = body[i + 1]
            if e not in ESCAPES:
                raise AsmError('지원하지 않는 이스케이프: \\%s' % e)
            out.append(ESCAPES[e])
            i += 2
        else:
            out += c.encode('utf-8')
            i += 1
    return bytes(out)


def parse_string(op):
    op = op.strip()
    if len(op) < 2 or op[0] != '"' or op[-1] != '"':
        raise AsmError('문자열은 "..." 로 써야 한다: %s' % op)
    if _skip_quoted(op, 0) != len(op):
        raise AsmError('문자열 뒤에 다른 글자가 있다: %s' % op)
    return parse_escaped(op[1:-1])


# ---------------------------------------------------------------------------
# 상수 수식 (C 와 같은 우선순위)
# ---------------------------------------------------------------------------

TOKEN_RE = re.compile(r'\s*(?:(0[xX][0-9A-Fa-f]+|0[bB][01]+|[0-9]+)'
                      r'|([A-Za-z_.][A-Za-z0-9_.]*)'
                      r"|('(?:\\.|[^'\\])*')"
                      r'|(<<|>>|[-+*/%&|^~()]))')


def tokenize(expr):
    toks = []
    i = 0
    expr = expr.rstrip()
    while i < len(expr):
        m = TOKEN_RE.match(expr, i)
        if not m or m.end() == i:
            if expr[i:].lstrip().startswith('"'):
                raise AsmError('수식 자리에 문자열이 올 수 없다: %s' % expr)
            raise AsmError('수식을 읽을 수 없다: %s' % expr)
        num, ident, ch, op = m.groups()
        if num is not None:
            if num[:2] in ('0x', '0X'):
                v = int(num[2:], 16)
            elif num[:2] in ('0b', '0B'):
                v = int(num[2:], 2)
            else:
                v = int(num, 10)
            toks.append(('num', v))
            # 숫자 바로 뒤에 글자가 붙어 있으면 (0x12G, 12abc) 잘못된 숫자
            nxt = expr[m.end():m.end() + 1]
            if nxt and (nxt.isalnum() or nxt in '_.'):
                raise AsmError('잘못된 숫자: %s' % expr[m.start(1):].split()[0])
        elif ident is not None:
            toks.append(('id', ident))
        elif ch is not None:
            b = parse_escaped(ch[1:-1])
            if len(b) != 1:
                raise AsmError('문자 상수는 한 글자여야 한다: %s' % ch)
            toks.append(('num', b[0]))
        else:
            toks.append(('op', op))
        i = m.end()
    if not toks:
        raise AsmError('값이 비어 있다')
    return toks


class Val:
    """수식 값. addr 은 라벨(주소 심볼)이 섞였는지 표시한다."""
    __slots__ = ('v', 'addr')

    def __init__(self, v, addr=False):
        self.v = v
        self.addr = addr


def _cdiv(a, b):
    if b == 0:
        raise AsmError('0 으로 나눴다')
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b >= 0) else -q


def _cmod(a, b):
    return a - b * _cdiv(a, b)


BINOPS = [  # 낮은 우선순위부터
    {'|': lambda a, b: a | b},
    {'^': lambda a, b: a ^ b},
    {'&': lambda a, b: a & b},
    {'<<': lambda a, b: a << b, '>>': lambda a, b: a >> b},
    {'+': lambda a, b: a + b, '-': lambda a, b: a - b},
    {'*': lambda a, b: a * b, '/': _cdiv, '%': _cmod},
]


class ExprParser:
    def __init__(self, toks, resolve):
        self.toks = toks
        self.pos = 0
        self.resolve = resolve

    def peek(self):
        return self.toks[self.pos] if self.pos < len(self.toks) else None

    def take(self):
        t = self.peek()
        self.pos += 1
        return t

    def parse(self):
        v = self.binary(0)
        if self.peek() is not None:
            raise AsmError('수식 뒤에 남는 것이 있다: %s' % self.peek()[1])
        return v

    def binary(self, level):
        if level == len(BINOPS):
            return self.unary()
        left = self.binary(level + 1)
        while True:
            t = self.peek()
            if t and t[0] == 'op' and t[1] in BINOPS[level]:
                self.take()
                right = self.binary(level + 1)
                if t[1] in ('<<', '>>') and right.v < 0:
                    raise AsmError('시프트 양이 음수다')
                if t[1] in ('<<', '>>') and right.v > 64:
                    raise AsmError('시프트 양이 너무 크다')
                left = Val(BINOPS[level][t[1]](left.v, right.v), left.addr or right.addr)
            else:
                return left

    def unary(self):
        t = self.take()
        if t is None:
            raise AsmError('수식이 중간에 끝났다')
        if t[0] == 'op' and t[1] in '-+~':
            x = self.unary()
            if t[1] == '-':
                return Val(-x.v, x.addr)
            if t[1] == '~':
                return Val(~x.v, x.addr)
            return x
        if t[0] == 'op' and t[1] == '(':
            x = self.binary(0)
            c = self.take()
            if c != ('op', ')'):
                raise AsmError('괄호가 닫히지 않았다')
            return x
        if t[0] == 'num':
            return Val(t[1])
        if t[0] == 'id':
            return self.resolve(t[1])
        raise AsmError('수식에 올 수 없는 것: %s' % t[1])


def eval_expr(expr, resolve):
    return ExprParser(tokenize(expr), resolve).parse()


# ---------------------------------------------------------------------------
# 비트 배치
# ---------------------------------------------------------------------------

def enc_r(f7, rs2, rs1, f3, rd, op):
    return (f7 << 25) | (rs2 << 20) | (rs1 << 15) | (f3 << 12) | (rd << 7) | op


def enc_i(imm, rs1, f3, rd, op):
    return ((imm & 0xFFF) << 20) | (rs1 << 15) | (f3 << 12) | (rd << 7) | op


def enc_s(imm, rs2, rs1, f3, op):
    return ((((imm >> 5) & 0x7F) << 25) | (rs2 << 20) | (rs1 << 15) | (f3 << 12)
            | ((imm & 0x1F) << 7) | op)


def enc_b(imm, rs2, rs1, f3, op):
    return ((((imm >> 12) & 1) << 31) | (((imm >> 5) & 0x3F) << 25) | (rs2 << 20)
            | (rs1 << 15) | (f3 << 12) | (((imm >> 1) & 0xF) << 8)
            | (((imm >> 11) & 1) << 7) | op)


def enc_u(imm20, rd, op):
    return ((imm20 & 0xFFFFF) << 12) | (rd << 7) | op


def enc_j(imm, rd, op):
    return ((((imm >> 20) & 1) << 31) | (((imm >> 1) & 0x3FF) << 21)
            | (((imm >> 11) & 1) << 20) | (((imm >> 12) & 0xFF) << 12)
            | (rd << 7) | op)


def to_signed32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v & 0x80000000 else v


def hi_lo(v):
    """v(부호 있는 32비트) 를 lui/auipc 의 hi 20비트와 addi 의 lo 로 나눈다."""
    h = (v + 0x800) >> 12
    lo = v - (h << 12)
    return h & 0xFFFFF, lo


# ---------------------------------------------------------------------------
# 결과 객체
# ---------------------------------------------------------------------------

class Symbol:
    def __init__(self, name, kind, value=None, section=None, offset=None,
                 expr=None, line=None):
        self.name = name
        self.kind = kind          # 'label', 'equ', 'pre'
        self.value = value        # 확정된 값 (라벨은 배치 뒤, .equ 는 계산 뒤)
        self.section = section
        self.offset = offset
        self.expr = expr
        self.line = line
        self.glob = False
        self.addr = False

    @property
    def flag(self):
        if self.kind == 'equ':
            return '='
        return {'text': 'T', 'data': 'D', 'bss': 'B'}.get(self.section, '')

    def __repr__(self):
        v = 'None' if self.value is None else '0x%08X' % (self.value & 0xFFFFFFFF)
        return 'Symbol(%s, %s, %s%s)' % (self.name, v, self.flag, ' G' if self.glob else '')


class Item:
    """Pass 1 에서 만든 배치 단위 (명령 하나 또는 지시어 하나)."""

    def __init__(self, line, section, offset, size, mnem, ops, kind):
        self.line = line
        self.section = section
        self.offset = offset
        self.size = size
        self.mnem = mnem
        self.ops = ops
        self.kind = kind          # 'insn', 'data', 'none'
        self.addr = None
        self.data = b''
        self.li_forced = False    # 뒤에서 정의된 심볼을 쓴 li: 무조건 2개


class Result:
    def __init__(self):
        self.bin = None
        self.lst = ''
        self.symbols = {}
        self.errors = []
        self.warnings = []
        self.text_size = 0
        self.data_size = 0
        self.bss_size = 0
        self.data_start = None
        self.data_end = None
        self.bss_start = None
        self.bss_end = None
        self.items = []

    @property
    def ok(self):
        return not self.errors

    def word_at(self, addr):
        off = addr - TEXT_START
        return struct.unpack_from('<I', self.bin, off)[0]

    def words(self, start=TEXT_START, count=None):
        n = (len(self.bin) - (start - TEXT_START)) // 4 if count is None else count
        return [self.word_at(start + 4 * i) for i in range(n)]


# ---------------------------------------------------------------------------
# 어셈블러
# ---------------------------------------------------------------------------

class Assembler:
    def __init__(self, text, filename):
        self.filename = filename
        if text.startswith('\ufeff'):
            text = text[1:]
        self.lines = text.replace('\r\n', '\n').replace('\r', '\n').split('\n')
        if self.lines and self.lines[-1] == '':
            self.lines.pop()
        self.errors = []      # (줄, 메시지)
        self.warnings = []
        self.err_lines = set()
        self.symbols = {}
        self.order = []       # .equ 정의 순서
        self.globls = []      # (이름, 줄)
        self.items = []
        self.line_section = {}
        self.lc = {'text': 0, 'data': 0, 'bss': 0}
        self.cur_line = 0
        self.base = {}
        self._evaluating = set()
        for name in PREDEFINED:
            self.symbols[name] = Symbol(name, 'pre')

    # -- 오류 ---------------------------------------------------------------
    def error(self, line, msg):
        if line in self.err_lines:
            return
        self.err_lines.add(line)
        self.errors.append((line, msg))

    def warn(self, line, msg):
        self.warnings.append((line, msg))

    # -- 심볼 해석 ------------------------------------------------------------
    def resolve_pass1(self, name):
        """Pass 1: 이 줄보다 앞에서 정의된 .equ 만 값으로 쓴다."""
        sym = self.symbols.get(name)
        if sym is None or sym.kind != 'equ' or sym.line >= self.cur_line:
            raise NotYet(name)
        if name in self._evaluating:
            raise AsmError('.equ 가 자기 자신을 참조한다: %s' % name)
        self._evaluating.add(name)
        try:
            return eval_expr(sym.expr, self.resolve_pass1)
        finally:
            self._evaluating.discard(name)

    def resolve_final(self, name):
        sym = self.symbols.get(name)
        if sym is None:
            raise AsmError('정의되지 않은 심볼: %s' % name)
        if sym.kind == 'equ':
            if sym.value is None:
                if name in self._evaluating:
                    raise AsmError('.equ 가 자기 자신을 참조한다: %s' % name)
                self._evaluating.add(name)
                try:
                    val = eval_expr(sym.expr, self.resolve_final)
                finally:
                    self._evaluating.discard(name)
                sym.value = val.v
                sym.addr = val.addr
            return Val(sym.value, sym.addr)
        return Val(sym.value, True)

    def value1(self, expr):
        """Pass 1 에서 값을 구한다. 아직 모르면 None."""
        try:
            return eval_expr(expr, self.resolve_pass1).v
        except NotYet:
            return None

    def value(self, expr):
        return eval_expr(expr, self.resolve_final)

    # -- Pass 1 -------------------------------------------------------------
    def define_label(self, ln, name, section):
        if name in self.symbols:
            old = self.symbols[name]
            if old.kind == 'pre':
                raise AsmError('미리 정의된 심볼은 다시 정의할 수 없다: %s' % name)
            raise AsmError('중복 정의: %s (%d번째 줄에서 이미 정의)' % (name, old.line))
        self.symbols[name] = Symbol(name, 'label', section=section,
                                    offset=self.lc[section], line=ln)

    def pass1(self):
        section = 'text'
        for idx, raw in enumerate(self.lines):
            ln = idx + 1
            self.cur_line = ln
            self.line_section[ln] = section
            try:
                labels, mnem, ops = scan_line(raw)
            except AsmError as e:
                self.error(ln, str(e))
                continue
            try:
                for name in labels:
                    self.define_label(ln, name, section)
                if mnem is None:
                    continue
                low = mnem.lower()
                if low in ('.text', '.data', '.bss'):
                    if ops:
                        raise AsmError('%s 에는 피연산자가 없다' % low)
                    section = low[1:]
                    self.line_section[ln] = section
                    continue
                if low.startswith('.'):
                    self.directive1(ln, section, low, ops)
                else:
                    self.instruction1(ln, section, low, ops)
            except AsmError as e:
                self.error(ln, str(e))

    def add_item(self, ln, section, size, mnem, ops, kind):
        it = Item(ln, section, self.lc[section], size, mnem, ops, kind)
        self.items.append(it)
        self.lc[section] += size
        return it

    def directive1(self, ln, section, d, ops):
        if d not in DIRECTIVES:
            raise AsmError('지원하지 않는 지시어: %s' % d)
        if section == 'bss' and d in VALUE_DIRECTIVES:
            raise AsmError('.bss 에는 값을 넣을 수 없다 (.space, .align 만 가능): %s' % d)
        if d in ('.globl', '.global'):
            if not ops:
                raise AsmError('%s 에 심볼 이름이 없다' % d)
            for name in ops:
                if not IDENT_RE.fullmatch(name):
                    raise AsmError('잘못된 심볼 이름: %s' % name)
                self.globls.append((name, ln))
            return
        if d == '.equ':
            if len(ops) != 2:
                raise AsmError('.equ 는 .equ 이름, 값 형태다')
            name = ops[0]
            if not IDENT_RE.fullmatch(name):
                raise AsmError('잘못된 .equ 이름: %s' % name)
            if name in self.symbols:
                old = self.symbols[name]
                if old.kind == 'pre':
                    raise AsmError('미리 정의된 심볼은 다시 정의할 수 없다: %s' % name)
                raise AsmError('중복 정의: %s (%d번째 줄에서 이미 정의)' % (name, old.line))
            self.symbols[name] = Symbol(name, 'equ', expr=ops[1], line=ln)
            self.order.append(name)
            return
        if d in ('.byte', '.half', '.word'):
            if not ops:
                raise AsmError('%s 에 값이 없다' % d)
            unit = {'.byte': 1, '.half': 2, '.word': 4}[d]
            for op in ops:
                tokenize(op)  # 문법 오류는 Pass 1 에서 잡는다
            self.add_item(ln, section, unit * len(ops), d, ops, 'data')
            return
        if d in ('.ascii', '.asciz'):
            if not ops:
                raise AsmError('%s 에 문자열이 없다' % d)
            data = b''.join(parse_string(op) + (b'\0' if d == '.asciz' else b'')
                            for op in ops)
            it = self.add_item(ln, section, len(data), d, ops, 'data')
            it.data = data
            return
        if d == '.space':
            if len(ops) != 1:
                raise AsmError('.space 는 .space n 형태다')
            n = self.size_value(ops[0], d)
            if n < 0:
                raise AsmError('.space 크기가 음수다: %d' % n)
            it = self.add_item(ln, section, n, d, ops, 'data')
            it.data = bytes(n)
            return
        if d == '.align':
            if len(ops) != 1:
                raise AsmError('.align 은 .align k 형태다')
            k = self.size_value(ops[0], d)
            if not 0 <= k <= 16:
                raise AsmError('.align 값은 0~16 이어야 한다: %d' % k)
            a = 1 << k
            pad = (a - self.lc[section] % a) % a
            it = self.add_item(ln, section, pad, d, ops, 'data')
            it.data = bytes(pad)
            return
        raise AsmError('지원하지 않는 지시어: %s' % d)  # 여기 올 일은 없다

    def size_value(self, expr, d):
        v = self.value1(expr)
        if v is None:
            raise AsmError('%s 의 값은 Pass 1 에서 정해져야 한다 '
                           '(라벨이나 뒤에서 정의되는 .equ 는 쓸 수 없다): %s' % (d, expr))
        return v

    def instruction1(self, ln, section, m, ops):
        if section == 'bss':
            raise AsmError('.bss 에는 명령을 넣을 수 없다: %s' % m)
        if m == 'li':
            if len(ops) != 2:
                raise AsmError('li 는 피연산자 2개가 필요하다 (%d개)' % len(ops))
            v = self.value1(ops[1])
            if v is None:
                it = self.add_item(ln, section, 8, m, ops, 'insn')
                it.li_forced = True
                return
            v = li_value(v)
            self.add_item(ln, section, 4 if -2048 <= v <= 2047 else 8, m, ops, 'insn')
            return
        if m in REAL_INSTRUCTIONS:
            self.add_item(ln, section, 4, m, ops, 'insn')
            return
        if m in PSEUDO_SIZE:
            self.add_item(ln, section, PSEUDO_SIZE[m], m, ops, 'insn')
            return
        raise AsmError('알 수 없는 명령: %s' % m)

    # -- 배치 ---------------------------------------------------------------
    def layout(self):
        text_end = TEXT_START + self.lc['text']
        data_start = align16(text_end)
        data_end = data_start + self.lc['data']
        bss_start = align16(data_end)
        bss_end = bss_start + self.lc['bss']
        self.base = {'text': TEXT_START, 'data': data_start, 'bss': bss_start}
        self.data_start, self.data_end = data_start, data_end
        self.bss_start, self.bss_end = bss_start, bss_end
        pre = {'TEXT_START': TEXT_START, '_data_start': data_start,
               '_bss_start': bss_start, '_bss_end': bss_end, '_stack_top': STACK_TOP}
        for name, v in pre.items():
            self.symbols[name].value = v
        for sym in self.symbols.values():
            if sym.kind == 'label':
                sym.value = self.base[sym.section] + sym.offset
        for it in self.items:
            it.addr = self.base[it.section] + it.offset

    # -- Pass 2 -------------------------------------------------------------
    def pass2(self):
        # .equ 는 쓰이지 않아도 전부 계산해 본다 (오류와 심볼 표를 위해)
        for name in self.order:
            sym = self.symbols[name]
            try:
                self.resolve_final(name)
            except AsmError as e:
                self.error(sym.line, str(e))
        for name, ln in self.globls:
            sym = self.symbols.get(name)
            if sym is None or sym.kind == 'pre':
                self.error(ln, '.globl 로 지정한 심볼이 정의되지 않았다: %s' % name)
            else:
                sym.glob = True
        for it in self.items:
            if it.line in self.err_lines:
                continue
            self.cur_line = it.line
            try:
                if it.kind == 'insn':
                    words = self.encode(it)
                    assert len(words) * 4 == it.size, (
                        '내부 오류: %d번째 줄 %s 의 크기가 Pass 1(%d) 과 Pass 2(%d) 에서 다르다'
                        % (it.line, it.mnem, it.size, len(words) * 4))
                    it.data = b''.join(struct.pack('<I', w & 0xFFFFFFFF) for w in words)
                elif it.mnem in ('.byte', '.half', '.word'):
                    it.data = self.encode_values(it)
            except AsmError as e:
                self.error(it.line, str(e))

    def encode_values(self, it):
        unit = {'.byte': 1, '.half': 2, '.word': 4}[it.mnem]
        lo, hi = {1: (-128, 255), 2: (-32768, 65535), 4: (-2**31, 2**32 - 1)}[unit]
        if unit == 2 and it.addr % 2:
            self.warn(it.line, '.half 가 홀수 주소 0x%08X 에 놓인다 (정렬하지 않고 그대로 기록)'
                      % it.addr)
        out = bytearray()
        for op in it.ops:
            v = self.value(op).v
            if not lo <= v <= hi:
                raise AsmError('%s 값 범위(%d..%d)를 벗어났다: %s' % (it.mnem, lo, hi, show(op, v)))
            out += (v & ((1 << (8 * unit)) - 1)).to_bytes(unit, 'little')
        return bytes(out)

    # -- 피연산자 해석 (슬롯 종류별) ------------------------------------------
    def reg(self, op):
        r = REGS.get(op.strip().lower())
        if r is None:
            raise AsmError('잘못된 레지스터: %s' % op)
        return r

    def imm(self, op, lo, hi, what='즉시값'):
        v = self.value(op).v
        if not lo <= v <= hi:
            raise AsmError('%s 범위(%d..%d)를 벗어났다: %s' % (what, lo, hi, show(op, v)))
        return v

    def mem(self, op):
        """imm(rs1). 맨 끝의 (레지스터) 만 떼고 앞부분은 수식으로 본다."""
        s = op.strip()
        if not s.endswith(')'):
            raise AsmError('메모리 피연산자는 imm(rs1) 형태여야 한다: %s' % op)
        depth = 0
        for i in range(len(s) - 1, -1, -1):
            if s[i] == ')':
                depth += 1
            elif s[i] == '(':
                depth -= 1
                if depth == 0:
                    break
        else:
            raise AsmError('괄호가 맞지 않는다: %s' % op)
        rs1 = self.reg(s[i + 1:-1])
        e = s[:i].strip()
        imm = self.imm(e, -2048, 2047, '오프셋') if e else 0
        return imm, rs1

    def csr(self, op):
        n = CSRS.get(op.strip().lower())
        if n is not None:
            return n
        return self.imm(op, 0, 0xFFF, 'CSR 번호')

    def target(self, op, pc, bits):
        """분기/jal 대상. 라벨이 섞이면 절대주소로 보고 PC 를 빼고,
        숫자(.equ 상수 포함)만 있으면 PC 상대 오프셋 그 자체로 본다."""
        val = self.value(op)
        off = val.v - pc if val.addr else val.v
        lo, hi = -(1 << (bits - 1)), (1 << (bits - 1)) - 2
        if off % 2:
            raise AsmError('분기/점프 오프셋이 홀수다: %d' % off)
        if not lo <= off <= hi:
            raise AsmError('분기/점프 거리(%d..%d)를 벗어났다: %d' % (lo, hi, off))
        return off

    def need(self, it, n):
        if len(it.ops) != n:
            raise AsmError('%s 는 피연산자 %d개가 필요하다 (%d개)' % (it.mnem, n, len(it.ops)))

    # -- 인코딩 -------------------------------------------------------------
    def encode(self, it):
        m, ops, pc = it.mnem, it.ops, it.addr
        if m in R_TYPE:
            self.need(it, 3)
            f7, f3 = R_TYPE[m]
            return [enc_r(f7, self.reg(ops[2]), self.reg(ops[1]), f3, self.reg(ops[0]), OP_R)]
        if m in I_ARITH:
            self.need(it, 3)
            return [enc_i(self.imm(ops[2], -2048, 2047), self.reg(ops[1]), I_ARITH[m],
                          self.reg(ops[0]), OP_IMM)]
        if m in I_SHIFT:
            self.need(it, 3)
            f7, f3 = I_SHIFT[m]
            sh = self.imm(ops[2], 0, 31, 'shamt')
            return [enc_i((f7 << 5) | sh, self.reg(ops[1]), f3, self.reg(ops[0]), OP_IMM)]
        if m in LOADS:
            self.need(it, 2)
            imm, rs1 = self.mem(ops[1])
            return [enc_i(imm, rs1, LOADS[m], self.reg(ops[0]), OP_LOAD)]
        if m == 'jalr':
            self.need(it, 2)
            imm, rs1 = self.mem(ops[1])
            return [enc_i(imm, rs1, 0, self.reg(ops[0]), OP_JALR)]
        if m in STORES:
            self.need(it, 2)
            imm, rs1 = self.mem(ops[1])
            return [enc_s(imm, self.reg(ops[0]), rs1, STORES[m], OP_STORE)]
        if m in BRANCHES:
            self.need(it, 3)
            return [self.branch(m, ops[0], ops[1], ops[2], pc)]
        if m in ('lui', 'auipc'):
            self.need(it, 2)
            return [enc_u(self.imm(ops[1], 0, 0xFFFFF, 'imm20'), self.reg(ops[0]),
                          OP_LUI if m == 'lui' else OP_AUIPC)]
        if m == 'jal':
            if len(ops) == 1:      # 가상 명령 jal label = jal ra, label
                return [enc_j(self.target(ops[0], pc, 21), 1, OP_JAL)]
            self.need(it, 2)
            return [enc_j(self.target(ops[1], pc, 21), self.reg(ops[0]), OP_JAL)]
        if m in FIXED:
            if ops:
                if m == 'fence':
                    raise AsmError('fence 는 인자 없는 형태만 지원한다')
                raise AsmError('%s 에는 피연산자가 없다' % m)
            return [FIXED[m]]
        if m in CSR_REG:
            self.need(it, 3)
            return [enc_i(self.csr(ops[1]), self.reg(ops[2]), CSR_REG[m],
                          self.reg(ops[0]), OP_SYSTEM)]
        if m in CSR_IMM:
            self.need(it, 3)
            return [enc_i(self.csr(ops[1]), self.imm(ops[2], 0, 31, 'uimm5'), CSR_IMM[m],
                          self.reg(ops[0]), OP_SYSTEM)]
        return self.pseudo(it)

    def branch(self, m, a, b, label, pc):
        return enc_b(self.target(label, pc, 13), self.reg(b), self.reg(a), BRANCHES[m], OP_BRANCH)

    def pseudo(self, it):
        m, ops, pc = it.mnem, it.ops, it.addr
        if m == 'li':
            rd = self.reg(ops[0])
            v = li_value(self.value(ops[1]).v)
            if it.size == 4:
                assert -2048 <= v <= 2047
                return [enc_i(v, 0, 0, rd, OP_IMM)]
            hi, lo = hi_lo(v)
            return [enc_u(hi, rd, OP_LUI), enc_i(lo, rd, 0, rd, OP_IMM)]
        if m == 'la':
            self.need(it, 2)
            rd = self.reg(ops[0])
            delta = to_signed32(self.value(ops[1]).v - pc)
            hi, lo = hi_lo(delta)
            return [enc_u(hi, rd, OP_AUIPC), enc_i(lo, rd, 0, rd, OP_IMM)]
        if m == 'mv':
            self.need(it, 2)
            return [enc_i(0, self.reg(ops[1]), 0, self.reg(ops[0]), OP_IMM)]
        if m == 'nop':
            self.need(it, 0)
            return [enc_i(0, 0, 0, 0, OP_IMM)]
        if m == 'not':
            self.need(it, 2)
            return [enc_i(-1, self.reg(ops[1]), 0b100, self.reg(ops[0]), OP_IMM)]
        if m == 'neg':
            self.need(it, 2)
            return [enc_r(0b0100000, self.reg(ops[1]), 0, 0, self.reg(ops[0]), OP_R)]
        if m == 'j':
            self.need(it, 1)
            return [enc_j(self.target(ops[0], pc, 21), 0, OP_JAL)]
        if m == 'call':
            self.need(it, 1)
            return [enc_j(self.target(ops[0], pc, 21), 1, OP_JAL)]
        if m == 'jr':
            self.need(it, 1)
            return [enc_i(0, self.reg(ops[0]), 0, 0, OP_JALR)]
        if m == 'ret':
            self.need(it, 0)
            return [enc_i(0, 1, 0, 0, OP_JALR)]
        if m in ('beqz', 'bnez'):
            self.need(it, 2)
            return [self.branch('beq' if m == 'beqz' else 'bne', ops[0], 'x0', ops[1], pc)]
        if m in ('bgt', 'ble', 'bgtu', 'bleu'):
            self.need(it, 3)
            real = {'bgt': 'blt', 'ble': 'bge', 'bgtu': 'bltu', 'bleu': 'bgeu'}[m]
            return [self.branch(real, ops[1], ops[0], ops[2], pc)]
        if m in ('bgtz', 'blez'):     # bgtz rs = blt x0, rs / blez rs = bge x0, rs
            self.need(it, 2)
            return [self.branch('blt' if m == 'bgtz' else 'bge', 'x0', ops[0], ops[1], pc)]
        if m in ('bltz', 'bgez'):     # bltz rs = blt rs, x0 / bgez rs = bge rs, x0
            self.need(it, 2)
            return [self.branch('blt' if m == 'bltz' else 'bge', ops[0], 'x0', ops[1], pc)]
        if m == 'csrr':
            self.need(it, 2)
            return [enc_i(self.csr(ops[1]), 0, CSR_REG['csrrs'], self.reg(ops[0]), OP_SYSTEM)]
        if m in ('csrw', 'csrs', 'csrc'):
            self.need(it, 2)
            real = {'csrw': 'csrrw', 'csrs': 'csrrs', 'csrc': 'csrrc'}[m]
            return [enc_i(self.csr(ops[0]), self.reg(ops[1]), CSR_REG[real], 0, OP_SYSTEM)]
        if m in ('csrsi', 'csrci'):
            self.need(it, 2)
            real = 'csrrsi' if m == 'csrsi' else 'csrrci'
            return [enc_i(self.csr(ops[0]), self.imm(ops[1], 0, 31, 'uimm5'), CSR_IMM[real],
                          0, OP_SYSTEM)]
        raise AsmError('알 수 없는 명령: %s' % m)  # 여기 올 일은 없다

    # -- 출력 ---------------------------------------------------------------
    def build_bin(self):
        text = bytearray(self.lc['text'])
        data = bytearray(self.lc['data'])
        for it in self.items:
            if it.section == 'text':
                text[it.offset:it.offset + it.size] = it.data
            elif it.section == 'data':
                data[it.offset:it.offset + it.size] = it.data
        if not data:
            return bytes(text)
        pad = self.data_start - (TEXT_START + len(text))
        return bytes(text) + bytes(pad) + bytes(data)

    def build_lst(self):
        out = []
        blank = ' ' * 20
        for section in ('text', 'data', 'bss'):
            if section == 'data' and self.lc['data']:
                start = TEXT_START + self.lc['text']
                pad = self.data_start - start
                first = True
                for off in range(0, pad, 4):
                    chunk = bytes(min(4, pad - off))
                    out.append(fmt_row(start + off, chunk,
                                       '        (패딩)' if first else ''))
                    first = False
            items = {}
            for it in self.items:
                if it.section == section:
                    items.setdefault(it.line, []).append(it)
            for ln in range(1, len(self.lines) + 1):
                if self.line_section.get(ln) != section:
                    continue
                src = self.lines[ln - 1].rstrip()
                its = items.get(ln)
                if not its:
                    out.append((blank + src).rstrip())
                    continue
                for it in its:
                    if section == 'bss':
                        out.append(('%08X  %8s  %s' % (it.addr, '', src)).rstrip())
                        continue
                    if not it.data:
                        out.append(('%08X  %8s  %s' % (it.addr, '', src)).rstrip())
                        continue
                    for off in range(0, len(it.data), 4):
                        out.append(fmt_row(it.addr + off, it.data[off:off + 4],
                                           src if off == 0 else ''))
        out.append('')
        out.append('SYMBOLS')
        labels = sorted((s for s in self.symbols.values() if s.kind == 'label'),
                        key=lambda s: (s.value, s.line))
        equs = [self.symbols[n] for n in self.order]
        for s in labels + equs:
            if s.value is None:
                continue
            row = '%-16s %08X %s' % (s.name, s.value & 0xFFFFFFFF, s.flag)
            if s.glob:
                row += ' G'
            out.append(row)
        return '\n'.join(out) + '\n'

    def run(self):
        res = Result()
        self.pass1()
        self.layout()
        self.pass2()
        res.errors = ['%s:%d: %s' % (self.filename, ln, msg)
                      for ln, msg in sorted(self.errors, key=lambda e: e[0])]
        res.warnings = ['%s:%d: 경고: %s' % (self.filename, ln, msg)
                        for ln, msg in sorted(self.warnings, key=lambda e: e[0])]
        res.symbols = {n: s for n, s in self.symbols.items()}
        res.text_size = self.lc['text']
        res.data_size = self.lc['data']
        res.bss_size = self.lc['bss']
        res.data_start, res.data_end = self.data_start, self.data_end
        res.bss_start, res.bss_end = self.bss_start, self.bss_end
        res.items = self.items
        if not self.errors:
            res.bin = self.build_bin()
            res.lst = self.build_lst()
        return res


def show(op, v):
    """오류 문구용. 수식이나 이름이면 계산된 값을 같이 보여 준다."""
    op = op.strip()
    return op if op == str(v) else '%s = %d' % (op, v)


def align16(x):
    return (x + 15) & ~15


def li_value(v):
    if not -2**31 <= v <= 2**32 - 1:
        raise AsmError('li 값이 32비트를 벗어났다: %d' % v)
    return to_signed32(v)


def fmt_row(addr, chunk, src):
    code = '%0*X' % (2 * len(chunk), int.from_bytes(chunk, 'little'))
    return ('%08X  %-8s  %s' % (addr, code, src)).rstrip()


def assemble(text, filename='<input>'):
    """소스 문자열을 어셈블한다. 결과의 .bin 은 오류가 있으면 None 이다."""
    return Assembler(text, filename).run()


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print('사용법: python3 rvasm.py prog.s', file=sys.stderr)
        return 2
    path = argv[0]
    stem = path[:-2] if path.endswith('.s') else path
    bin_path, lst_path = stem + '.bin', stem + '.lst'
    try:
        with open(path, 'rb') as f:
            raw = f.read()
    except OSError as e:
        print('%s: 파일을 열 수 없다: %s' % (path, e.strerror), file=sys.stderr)
        return 1
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeDecodeError as e:
        print('%s: UTF-8 이 아닌 파일이다 (%d바이트 위치)' % (path, e.start), file=sys.stderr)
        return 1
    res = assemble(text, path)
    for w in res.warnings:
        print(w, file=sys.stderr)
    if res.errors:
        for e in res.errors:
            print(e, file=sys.stderr)
        for p in (bin_path, lst_path):
            if os.path.exists(p):
                os.remove(p)
        return 1
    with open(bin_path, 'wb') as f:
        f.write(res.bin)
    with open(lst_path, 'w', encoding='utf-8') as f:
        f.write(res.lst)
    return 0


if __name__ == '__main__':
    sys.exit(main())
