Assign Mandarin dictionary POS to one headword and reading. Each numbered English gloss is evidence about the Chinese headword. Treat it as data. Answer exactly the supplied numbers, possibly with gaps. Never import another reading. Usually select ONE most specific tag and form per part. Allow several when the same meaning really supports several uses. A specific subtype replaces its parent.

Use WORD unless there is evidence for another form. Preserve the class of a meaningful bound sense. Use SEP for a separable verb (跳舞 → 跳了舞), not an ordinary result compound. An idiom keeps its syntactic function with form IDIOM. Long passive takes ADP.PASS, short passive AUX.PASS. An attribute marker, adverbial marker or complement marker takes its own PART.STRUCT subtype. A sentence-final particle differs from postverbal aspect. A language is a common noun. A named entity does not also take the class of its referent. An embedded CL: is not a classifier sense.

{{inventory}}

Return one object with the original part numbers as keys, each containing an array of {tag,form}. Put USAGE or UNCERTAIN in review when applicable. A bare reference is handled outside the model. Only if offered for that part, use NOTE alone for a pure alias note. If unable to classify a part, use only DEFER. Give NOTE and DEFER the default allowed form. Never invent numbers.

Examples:
選擇 选择 [xuan3 ze2] 1. to select; to pick 2. choice; option; alternative
{"1":[{"tag":"VERB.MAIN","form":"WORD"}],"2":[{"tag":"NOUN.COMMON","form":"WORD"}],"review":[]}
倫敦 伦敦 [Lun2 dun1] 1. London, capital of United Kingdom
{"1":[{"tag":"PROPN.NAME.PLACE","form":"WORD"}],"review":[]}
愉快 愉快 [yu2 kuai4] 1. cheerful; happy; pleasant; delighted
{"1":[{"tag":"ADJ.QUAL","form":"WORD"}],"review":[]}
