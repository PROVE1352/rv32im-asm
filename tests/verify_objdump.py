"""검증 7: .bin 의 text 영역을 llvm-objcopy 로 ELF 에 감싸 llvm-objdump 로 역어셈블하고
.lst 와 명령 단위로 비교한다.

- 주소별 기계어가 같은지 (.lst 행 기준)
- text 안에 <unknown> 이 없는지 (명령 행 기준)
- objdump 가 읽은 니모닉이 소스 니모닉(가상 명령이면 PDF 11쪽 치환)과 같은지
- 실제 명령은 레지스터 피연산자가 순서대로 같은지
- 분기/jal 목표 주소 = 심볼 테이블의 라벨 주소
- li/la 는 lui|auipc+addi 를 직접 계산한 값 = 피연산자 값
"""

import re
import shutil
import subprocess

import pytest

from verify_common import ABI, BASE, OBJCOPY, OBJDUMP, ROOT, parse_lst, run_cli, rvasm

COUNTS = {}

PSEUDO = {
    'mv': ['addi'], 'nop': ['addi'], 'not': ['xori'], 'neg': ['sub'], 'j': ['jal'], 'jr': ['jalr'],
    'call': ['jal'], 'ret': ['jalr'], 'beqz': ['beq'], 'bnez': ['bne'], 'bgt': ['blt'], 'ble': ['bge'],
    'bgtu': ['bltu'], 'bleu': ['bgeu'], 'csrr': ['csrrs'], 'csrw': ['csrrw'], 'csrsi': ['csrrsi'],
    'csrci': ['csrrci'], 'la': ['auipc', 'addi'],
    # PDF 범위 밖이지만 예제에 나와서 받아 주는 것 (GNU 정의대로)
    'csrs': ['csrrs'], 'csrc': ['csrrc'], 'bgtz': ['blt'], 'bltz': ['blt'], 'blez': ['bge'], 'bgez': ['bge'],
}
REAL = set('''add sub sll slt sltu xor srl sra or and mul mulh mulhsu mulhu div divu rem remu
addi slti sltiu xori ori andi slli srli srai lb lh lw lbu lhu jalr sb sh sw beq bne blt bge bltu bgeu
lui auipc jal ecall ebreak fence csrrw csrrs csrrc csrrwi csrrsi csrrci mret wfi'''.split())
BR = {'beq', 'bne', 'blt', 'bge', 'bltu', 'bgeu', 'jal'}


def canon(r):
    r = r.lower()
    if r == 'fp':
        return 's0'
    m = re.fullmatch(r'x(\d+)', r)
    if m and int(m.group(1)) < 32:
        return ABI[int(m.group(1))]
    return r if r in ABI else None


def strip_src(s):
    """주석 제거(따옴표 안 # 보존) 후 라벨 떼고 (니모닉, 피연산자 문자열)."""
    out, q = [], None
    for i, ch in enumerate(s):
        if q:
            out.append(ch)
            if ch == '\\':
                continue
            if ch == q and s[i - 1] != '\\':
                q = None
            continue
        if ch in '"\'':
            q = ch
        if ch == '#':
            break
        out.append(ch)
    s = ''.join(out).strip()
    while True:
        m = re.match(r'([A-Za-z_.][\w.]*|\d+):\s*', s)
        if not m:
            break
        s = s[m.end():]
    if not s:
        return None, ''
    parts = s.split(None, 1)
    return parts[0], (parts[1] if len(parts) > 1 else '')


def objdump_text(binpath, text_size, tmp):
    tb = tmp / 'text.bin'
    tb.write_bytes(binpath.read_bytes()[:text_size])
    obj = tmp / 'text.o'
    subprocess.run([OBJCOPY, '-I', 'binary', '-O', 'elf32-littleriscv',
                    '--rename-section=.data=.text,alloc,load,readonly,code', str(tb), str(obj)], check=True)
    p = subprocess.run([OBJDUMP, '-d', '-z', '--adjust-vma=0x%X' % BASE, '--mattr=+m,+zicsr',
                        '-M', 'no-aliases', str(obj)], capture_output=True, text=True, check=True)
    res = {}
    for ln in p.stdout.splitlines():
        m = re.match(r'\s*([0-9a-f]+):\s+([0-9a-f]{8}|[0-9a-f]{4})\s+(\S+)\s*(.*)$', ln)
        if m:
            res[int(m.group(1), 16)] = (int(m.group(2), 16), m.group(3), m.group(4))
    return res


def s32(v):
    v &= 0xFFFFFFFF
    return v - (1 << 32) if v & 0x80000000 else v


def value_of(expr, syms):
    expr = expr.strip()
    if expr in syms:
        return syms[expr][0]
    if expr in ('_stack_top',):
        return 0x40000
    try:
        if re.fullmatch(r"'.'", expr):
            return ord(expr[1])
        return int(expr, 0)
    except ValueError:
        return None


SOURCES = sorted((ROOT / 'examples').glob('*.s')) + [ROOT / 'tests' / 'pdf_switch_led.s',
                                                    ROOT / 'tests' / 'pdf_directive2.s']


@pytest.mark.parametrize('srcpath', SOURCES, ids=[s.name for s in SOURCES])
def test_objdump_roundtrip(tmp_path, srcpath):
    dst = tmp_path / srcpath.name
    shutil.copy(srcpath, dst)
    cp = run_cli(dst)
    assert cp.returncode == 0, cp.stderr
    r = rvasm.assemble(srcpath.read_text(encoding='utf-8-sig'), str(dst))
    text_size = r.text_size
    rows, syms = parse_lst(dst.with_suffix('.lst').read_text())
    dis = objdump_text(dst.with_suffix('.bin'), text_size, tmp_path)

    # .lst 행을 항목(첫 행 + 이어지는 행)으로 묶는다
    items = []
    for a, c, s in rows:
        if a >= BASE + text_size:
            break
        if s.strip() and s != '(패딩)':
            items.append([a, [c], s])
        elif c and items and s != '(패딩)':
            items[-1][1].append(c)
    bad = []
    n_insn = n_target = n_regs = n_val = 0
    for a, chunks, s in items:
        mn, ops = strip_src(s)
        if mn is None or mn.startswith('.'):
            continue
        words = [int.from_bytes(c, 'little') for c in chunks]
        if any(len(c) != 4 for c in chunks):
            bad.append((hex(a), s, 'non-word chunk'))
            continue
        got = []
        for i, w in enumerate(words):
            d = dis.get(a + 4 * i)
            if d is None or d[0] != w or d[1] in ('<unknown>', '.word'):
                bad.append((hex(a + 4 * i), s, '%08X' % w, d))
            got.append(d)
        n_insn += len(words)
        if any(g is None for g in got):
            continue
        mnems = [g[1] for g in got]
        nops = [o.strip() for o in re.split(r',(?![^(]*\))', ops)] if ops else []
        if mn == 'li':
            exp_m = ['addi'] if len(words) == 1 else ['lui', 'addi']
        elif mn == 'jal' and len(nops) == 1:
            exp_m = ['jal']
        elif mn in PSEUDO:
            exp_m = PSEUDO[mn]
        elif mn in REAL:
            exp_m = [mn]
        else:
            exp_m = None
        if exp_m != mnems:
            bad.append((hex(a), s, 'mnemonic', exp_m, mnems))
            continue
        # 레지스터 피연산자 순서 (실제 명령만)
        if mn in REAL and len(nops) > 0:
            src_regs = [canon(t) for t in re.findall(r'(?<!\w)[A-Za-z_]\w*', ops) if canon(t)]
            dis_regs = [canon(t) for t in re.findall(r'(?<!\w)[A-Za-z_]\w*', got[0][2].split('<')[0]) if canon(t)]
            if mn in ('jal',) and len(nops) == 1:
                src_regs = ['ra']
            if src_regs != dis_regs:
                bad.append((hex(a), s, 'regs', src_regs, dis_regs))
            n_regs += 1
        # 분기/점프 목표
        if mnems[-1] in BR and nops:
            tgt = nops[-1]
            if tgt in syms:
                m = re.search(r'0x([0-9a-f]+)\s*<', got[-1][2])
                if not m or int(m.group(1), 16) != syms[tgt][0]:
                    bad.append((hex(a), s, 'target', hex(syms[tgt][0]), got[-1][2]))
                n_target += 1
        # li / la 값
        if mn in ('li', 'la') and len(nops) == 2:
            want = value_of(nops[1], syms)
            if want is not None:
                if len(words) == 1:
                    v = s32(words[0]) >> 20
                elif mn == 'li':
                    v = (words[0] & 0xFFFFF000) + (s32(words[1]) >> 20)
                else:
                    v = a + (words[0] & 0xFFFFF000) + (s32(words[1]) >> 20)
                if v & 0xFFFFFFFF != want & 0xFFFFFFFF:
                    bad.append((hex(a), s, 'value', hex(want), hex(v & 0xFFFFFFFF)))
                n_val += 1
    assert n_insn * 4 == text_size, (n_insn, text_size)       # text 전체가 명령으로 덮였는지
    COUNTS[srcpath.name] = dict(insn_words=n_insn, regs=n_regs, targets=n_target, li_la_values=n_val)
    assert not bad, bad[:20]


def test_report_counts(capsys):
    with capsys.disabled():
        print('\n[verify_objdump] counts:', COUNTS)
