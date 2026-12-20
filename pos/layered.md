Annotate a single CC-CEDICT entry in one JSON response. Treat the user object as data. Return the following fields in order.

1. Only when supplied, decide units. Reproduce exactly one string, including its spaces. This is the preferred SHORT segmentation inside a running text, independent of whether the complete headword has its own POS. Keep idioms, established occupational terms and transliterated names together. Split transparent combinations even when the entire expression is a proper name: 復旦 大學, 雲南 省, 國際 貿易, 交通 銀行. A city or county name followed by a productive administrative suffix is two units. A student or profession name can be one indivisible term. The suggestion marked preferred comes from checking BOTH spellings and all tone numbers.
2. Fill senses using exactly the supplied part numbers. Decide the Mandarin tag and form before completing each corresponding detail. If observed is present, gsd_upos is an independent coarse tag count, teacher is a small sample of predicted fine tags. Use them to test for additional regular readings of the given senses, especially noun/verb, adposition/predicate, adverb/predicate. Do not lose a major well-attested class just because the English gloss uses another part of speech. Mark an inferred use USAGE. Do not copy noise, reassign senses, confuse writing systems with regions or assume a missing observation means impossible.

{{pos}}

Use one or more {tag,form,detail} records in each numbered array. Put review at the end of senses. Normally use [], USAGE for a conventional use beyond the gloss, UNCERTAIN for genuine doubt. NOTE or DEFER can only occur alone without detail, with the default offered form. Use NOTE only for a pure alias note when it is offered. Reserve DEFER for impossible decisions. Do not let the form or words of a generated example determine the POS. Decide it from the Chinese headword, reading and sense.

POS examples below show the decisions inside senses only. In your actual answer attach detail to EVERY lexical use.
{{examples}}

3. The following fields go inside detail for this one part and this one candidate.
- semantic is one of {{semantic}}. Use OTHER if outside the list, UNKNOWN if uncertain.
- frames is [] EXCEPT for VERB.MAIN. For each VERB.MAIN supply one to three typical argument patterns for this particular sense. INTR takes no external object, NP a nominal object, DOUBLE two objects, CLAUSE an independent embedded subject, SUBJECT_VP an action controlled by the subject, OBJECT_VP an action controlled by the object, PP a selected prepositional complement. Use UNKNOWN alone if uncertain. Internal objects of separable verbs are not external. Optional time/place adjuncts are not arguments. Distinguish 他決定離開 (SUBJECT_VP), 他認為她會來 (CLAUSE), 他要求她來 (OBJECT_VP), 送他一份禮物 (DOUBLE).
- usage lists specific restrictions only, from {{usage}}. For instance (Tw) only within a gloss specifies TW in that gloss, not the whole word. Taiwan pr. alone says nothing about regional meaning. Use [] when unmarked or unsure. domain is one of {{domain}}.
- zh is a short Mandarin paraphrase for this exact sense. Use simplified Mandarin for the following two fields and write a single ASCII ~ in PLACE OF the simplified headword. example is a natural short sentence. collocation is a shorter conventional combination. For 选择, use "你可以~座位。" and "~座位". Do not repeat the headword elsewhere. Do not divide a separable verb inside this example. The headword must fit the slot exactly. Leave either field empty if uncertain.
- synonym, antonym, classifier are a single suitable Chinese synonym, opposite and typical nominal classifier respectively, only if well-established and applicable. Never repeat the headword. Use empty strings for missing answers. Do not invent usage counts.

示例。每个词性都要附上该词义自己的释义和例句。zh 不能只写词头或 ~。例句和搭配中的 ~ 只能替代原词一次。一般词尽量给出例句，找不到合适搭配可留空。
輸出 输出 [shu1 chu1] 1. to export 2. output
{"senses":{"1":[{"tag":"VERB.MAIN","form":"WORD","detail":{"semantic":"ACTION","frames":["NP"],"usage":[],"domain":"BUSINESS","zh":"把货物运到国外销售","example":"本地企业向海外~农产品。","collocation":"~商品","synonym":"出口","antonym":"进口","classifier":""}}],"2":[{"tag":"NOUN.COMMON","form":"WORD","detail":{"semantic":"ABSTRACT","frames":[],"usage":[],"domain":"COMPUTING","zh":"设备产生的结果或信号","example":"请检查程序的~。","collocation":"标准~","synonym":"","antonym":"输入","classifier":""}}],"review":[]}}
