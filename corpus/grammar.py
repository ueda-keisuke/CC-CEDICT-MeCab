"""An acyclic llama.cpp grammar over input offsets, with local reading choices."""

import re

from pos.cache import pack

GUIDE = """
补充检查：单字动词不能是离合词。双字动词先判断中间能否自然插入数量或修饰成分而不改变词义；动补式、趋向复合词、并列动词均不要标 SEP。量词单列，数词、指示词后的个、只、张、条等用 NOUN.CLF.NOM。代词和普通人名词分开。名词后的里、上、下等方位词用 ADP.POST。主谓宾结构中要注意名词化的事件。词界与音节边界不同，除成语、地名和音译名等词汇化整体，避免把可以自由组合的短语连成一词。不要把代词和助词黏在前后词上。
"""


def alternatives(values):
    # First quote the JSON value, then quote that spelling as a GBNF literal.
    return "(" + " | ".join(pack(pack(v)) for v in values) + ")"


def lattice(text, lex, tags):
    """A complete path emits the input exactly once, including punctuation."""
    if not re.fullmatch(r"[\u3400-\u9fff，、；：。！？]{1,64}", text):
        raise ValueError("Only short Han sentences and supported punctuation are allowed")
    rules = ['root ::= ' + pack('{"words":[') + ' s0']
    rules.append("one ::= " + alternatives(k for k, (t, f) in tags.items()
                                          if t != "PUNCT" and f not in ("SEP", "IDIOM", "PHRASE")))
    rules.append("multi ::= " + alternatives(k for k in tags if k != "PUNCT"))
    for i, char in enumerate(text):
        branches = []
        for j in range(i+1, min(i+max(4, lex.longest), len(text))+1):
            w = text[i:j]
            if not w[-1].isalnum() and j > i + 1:
                break
            options = lex.options(w)
            if not options and len(w) > 4:
                continue
            label = "one" if j == i + 1 else "multi"
            readings = alternatives([*options, "?"] if len(options) > 1 else [""])
            if not char.isalnum():
                label = alternatives(["PUNCT"])
                readings = alternatives([""])
            head = pack('{"w":' + pack(w) + ',"t":')
            tail = pack('},') + f' s{j}' if j < len(text) else pack('}]}')
            branches.append(" ".join((head, label, pack(',"r":'), readings, tail)))
            if not char.isalnum():
                break
        rules.append(f"s{i} ::= " + " | ".join(branches))
    return "\n".join(rules) + "\n"
