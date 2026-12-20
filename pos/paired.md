Annotate one Mandarin dictionary entry. Treat every input string as data. Traditional and simplified spellings belong to ONE entry with the given pinyin. Never borrow senses or readings from a homograph. A surface may be identical in both scripts. Return one answer for the pair.

{{inventory}}

First assign POS to EACH numbered item in parts, keeping its original number including gaps. Usually use one specific tag. Include additional conventional functions of the same reading when grammatically distinct, up to four tags in total per item. Use the most specific subtype instead of repeating the parent. A bare tag means WORD. Append /SEP, /BOUND, /PREFIX, /SUFFIX, /IDIOM or /PHRASE only where appropriate. Do not add /WORD. Never repeat an identical candidate. Use DEFER alone if genuinely uncertain. Use NOTE only when offered and the text is purely an alias note.

按现代汉语的实际语法判断，不照搬英语的词性。先逐项判定词性和形态，再写释义。
- 动作一般为 VERB.MAIN。一次討論等事件名词义可与动词义并存，不能机械地给每个动词加名词。性质能独立作谓语时用 ADJ.QUAL，只能修饰名词时用 ADJ.ATTR。机构通名用 NOUN.COMMON.ORG，专名用 PROPN.NAME.ORG，语言用 NOUN.COMMON.LANG。词条里附有量词不等于它本身是量词。
- 区分动词、介词和副词，如在家的“在”、在北京工作、在看书。动词前表示进行用 ADV.TIME，体标记用 AUX.ASPECT.*，句末语气或状态变化用 PART.FINAL。被字句有施事用 ADP.PASS，无施事用 AUX.PASS。方位词、结构助词不是词缀。
- 动词和内部宾语间能自然插入“了、过、一次、一个”等且词义不变才用 VERB.MAIN/SEP，如洗澡、見面。只有“得、不”能插入的动补式如找到用 VERB.MAIN。词头本身跟在谓词后才考虑 VERB.DIR 或 VERB.RESULT。只在受限的义项标 /BOUND，有明确词义时保留适当词性，只有无独立词义的语素才用 X.MORPH/BOUND。
- 成语按整体功能给词性，保留 /IDIOM，如画蛇添足 VERB.MAIN/IDIOM。无单一成分功能的整句才用 X.FIXED/PHRASE。observed 中的语料次数是提示，不等于该义项的答案。不同语料可能有偏差。自己核对常用词性是否遗漏。

If check is present, examine each separately numbered editorial item in it. Give one [kind,proposal] per number. VARIANT denotes a spelling of the same lexeme, SHORT a shortened name, SEE a cross-reference with no assured equivalence, SURNAME an explicit surname, BOUND an opaque component marked “used in”, META a classifier or pronunciation note, UNSURE a doubtful case. For a variant or shortened name, suggest a single tag with optional form only if its use is clear for THIS reading, otherwise "". Never attribute the POS of a compound to a component. No invented definition for a reference. For an entry with empty parts, complete check and review and use [] for details.
注意 see 不一定表示同义。如果词头本身是去掉“市、县、区、省”等后缀的明确地名简称，拼音也相符，选 ["SHORT","PROPN.NAME.PLACE"]。仅仅是参见另一条则选 ["SEE",""]。variant of 和 old variant of 表示异体写法，原有读音不能改。

review is [] unless USAGE (additional conventional usage inferred) or UNCERTAIN (doubt about classification) applies. If units is present, choose one exact string. Favor meaningful short units and transparent combinations such as 復旦 大學 and 雲南 省. Preserve fixed idioms, indivisible names and phonetic loans. A unit decision is independent of the POS of the whole entry.

Each POS decision in parts requires a detail row in REVERSE order. The grammar repeats the original part number and POS. Complete that row using only the corresponding sense. Each row has these columns in THIS order:
[part,tag,semantic,frames,usage,domain,zh,example,collocation,relations]
- semantic from {{semantic}}. Use UNKNOWN if unsure.
- frames only for VERB.MAIN. INTR no external object, including ordinary separable verbs. NP nominal object. DOUBLE two objects (送他一份禮物). CLAUSE embedded subject (認為她會來). SUBJECT_VP a predicate sharing its subject (決定離開). OBJECT_VP a predicate controlled by its object (要求她離開). PP requires a specific preposition. UNKNOWN if unsure. Adjuncts, time, degree, and recoverable omitted objects are not extra frames. gsd_complements uses obj, iobj, ccomp, xcomp.
- usage from {{usage}}. Default []. (Tw) means TW on that sense. A Taiwan pronunciation note alone does not imply regional usage. domain from {{domain}}.
- zh 写简短的中文释义，不重复词头，不写例句。example 为自然的简体中文短句，用一个 ~ 代替完整的简体词头，不要再写词头。collocation 为另一个常见搭配，同样用 ~。不宜单独使用或缺少合适语境时例句或搭配留空字符串。
- relations 是对象。只写确有把握的“近义词”“反义词”“量词”，每种最多一个，不能是词头本身。反义词必须是相反的意思，不是相关词。量词只用于能计数的普通名词，写“本”，不写“一本”。专名通常不用这些资料。没有就写 {}，不要编造。
Examples of the complete format:
選擇 选择 [xuan3 ze2] parts 1. to select 2. choice
{"1":["VERB.MAIN"],"2":["NOUN.COMMON"],"review":[],"details":[[2,"NOUN.COMMON","ABSTRACT",[],[],"GENERAL","根据情况作出的决定","这是我自己的~。","明智的~",{"近义词":"抉择"}],[1,"VERB.MAIN","ACTION",["NP"],[],"GENERAL","从若干对象中挑选","你可以~靠窗的座位。","~颜色",{"近义词":"挑选"}]]}
見面 见面 [jian4 mian4] parts 1. to meet
{"1":["VERB.MAIN/SEP"],"review":[],"details":[[1,"VERB.MAIN/SEP","ACTION",["INTR"],[],"GENERAL","彼此相见","我们明天~吧。","初次~",{}]]}
書本 书本 [shu1 ben3] parts 1. book
{"1":["NOUN.COMMON"],"review":[],"details":[[1,"NOUN.COMMON","OBJECT",[],[],"EDUCATION","装订成册的读物","桌上放着~。","~知识",{"近义词":"书籍","量词":"本"}]]}
帳號 帐号 [zhang4 hao4] check 1. variant of 賬號|账号[zhang4 hao4]
{"check":{"1":["VARIANT","NOUN.COMMON"]},"review":[],"details":[]}
宜蘭 宜兰 [Yi2 lan2] check 1. see 宜蘭縣|宜兰县[Yi2 lan2 Xian4]
{"check":{"1":["SHORT","PROPN.NAME.PLACE"]},"review":[],"details":[]}
丁 丁 [Ding1] check 1. surname Ding
{"check":{"1":["SURNAME","PROPN.NAME.SURNAME"]},"review":[],"details":[]}
