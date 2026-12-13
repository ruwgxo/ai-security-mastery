"""Extract and write back the Python code blocks of v2 section files (added for chapter 4, whose code
sits in prose_content blocks rather than in deliverables).
  python3 tools/code_blocks.py extract OUTDIR SECTION.yaml...    writes OUTDIR/<stem>.<n>.py, n = 0-based
                                                                  order of the file's python code blocks
  python3 tools/code_blocks.py writeback FIXDIR SECTION.yaml...  puts each FIXDIR/<stem>.<n>.py back into
                                                                  its block, replacing only that literal block
Writeback checks that nothing but the replaced blocks' text changed and that each equals its file."""
import sys, os, re, copy, yaml

def tree_blocks(node, out):
    if isinstance(node, dict):
        if node.get('type') == 'code' and node.get('lang') == 'python':
            out.append(node)
        for v in node.values(): tree_blocks(v, out)
    elif isinstance(node, list):
        for v in node: tree_blocks(v, out)
    return out

def text_blocks(lines):
    """(first, end) line ranges of the literal content of each python code block, in document order."""
    spans = []
    for i, l in enumerate(lines):
        m = re.match(r'^(\s*)- type: code$', l)
        if not m or i + 2 >= len(lines): continue
        ind = m.group(1) + '  '
        if lines[i + 1] != ind + 'lang: python' or not re.match(re.escape(ind) + r'text: \|[-+]?$', lines[i + 2]):
            continue
        k = i + 3
        while k < len(lines) and (lines[k].strip() == '' or lines[k].startswith(ind + '  ')): k += 1
        while lines[k - 1].strip() == '': k -= 1
        spans.append((i + 3, k, ind + '  '))
    return spans

def main():
    mode, d, files = sys.argv[1], sys.argv[2], sys.argv[3:]
    os.makedirs(d, exist_ok=True) if mode == 'extract' else None
    for f in files:
        stem = os.path.basename(f)[:-5]
        text = open(f).read()
        tree = yaml.safe_load(text)
        blocks = tree_blocks(tree, [])
        if mode == 'extract':
            for n, b in enumerate(blocks):
                open(os.path.join(d, f'{stem}.{n}.py'), 'w').write(b['text'])
            print(stem, len(blocks), 'python blocks')
            continue
        lines = text.split('\n')
        spans = text_blocks(lines)
        assert len(spans) == len(blocks), f'{f}: {len(spans)} literal blocks in text, {len(blocks)} in tree'
        new_texts = {}
        for n, b in enumerate(blocks):
            p = os.path.join(d, f'{stem}.{n}.py')
            if os.path.exists(p):
                new = open(p).read().rstrip('\n') + '\n'
                if new != b['text']: new_texts[n] = new
        if not new_texts: continue
        for n in sorted(new_texts, reverse=True):
            a, z, ind = spans[n]
            lines[a:z] = [(ind + l) if l else '' for l in new_texts[n].rstrip('\n').split('\n')]   # keep whitespace-only lines
        out = '\n'.join(lines)
        after = yaml.safe_load(out)
        b1, b2 = copy.deepcopy(tree), copy.deepcopy(after)
        for x in tree_blocks(b1, []): x.pop('text')
        for x in tree_blocks(b2, []): x.pop('text')
        assert b1 == b2, f'{f}: something other than python block text changed'
        ab = tree_blocks(after, [])
        for n, new in new_texts.items():
            assert ab[n]['text'] == new, f'{f}: block {n} does not equal its file'
        for n, b in enumerate(blocks):
            if n not in new_texts: assert ab[n]['text'] == b['text'], f'{f}: block {n} changed unexpectedly'
        open(f, 'w').write(out)
        print(stem, 'blocks replaced:', sorted(new_texts))

if __name__ == '__main__':
    main()
