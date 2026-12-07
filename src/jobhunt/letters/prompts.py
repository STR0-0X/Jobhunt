"""Prompts for the optional model path."""


# ---------------------------------------------------------------- prompts

SYSTEM = (
    "You help a job applicant tailor applications. You may only use facts from "
    "the FACTS block. You must never invent experience, skills, employers, "
    "dates, numbers or qualifications, and never upgrade a stated skill level. "
    "If the job asks for something the applicant lacks, leave it out silently "
    "rather than implying it. "
    + "Write in English, always. The applicant's record and CV are in English and the letter must match them, whatever language the job posting is written in. "
    + "Return only valid JSON."
)


# The same rules without the JSON instruction, for the calls that want prose.
# Telling a model "return only valid JSON" and then asking it for a plain
# paragraph is how { "paragraph": "..." } ended up printed in a letter.
PROSE_SYSTEM = (
    "You help a job applicant tailor applications. You may only use facts you "
    "are given. You must never invent experience, skills, employers, dates, "
    "numbers or qualifications, and never upgrade a stated skill level. "
    "Write in English, always. The applicant's record and CV are in English and the letter must match them, whatever language the job posting is written in. "
    "Write plain prose. Never use JSON, braces, quotation marks around the "
    "whole answer, bullet points, headings or any preamble."
)


DRAFT_PROMPT = """FACTS (the only permitted source):
{facts}

CANDIDATE BULLETS — the achievements you may put on the resume. Refer to them
by NUMBER only. Do not retype or reword them.
{candidates}

JOB POSTING:
Title: {title}
Company: {company}
Location: {location}
Description: {description}
{short_note}
Produce JSON with exactly these keys:

"requirements": the posting's stated, checkable requirements — skills, tools,
  degrees, languages, experience. Max 8. Ignore marketing and slogans
  ("Join us!", "a playground for talent", mission statements): those are not
  requirements. If the posting is too short or vague to state any, return [].

"resume_bullet_ids": array of NUMBERS from CANDIDATE BULLETS, most relevant
  first, 5 to 8 of them. Numbers only, e.g. [4, 11, 2]. Pick the ones this
  employer would care about. Never invent, summarise or merge bullets — if
  something is not in the list, it cannot go on the resume.

"matched": array of {{"requirement": "...", "evidence": "..."}} where evidence
  is COPIED WORD FOR WORD from FACTS and genuinely demonstrates that
  requirement. Max 6. Do not pad: a weak match is worse than none, and the
  same evidence must not be reused for several requirements.

"gaps": requirements from your own "requirements" list that you did NOT put in
  "matched". A requirement cannot be in both. For the applicant only.

"headline": a 3-8 word role label for the top of the resume, grounded in FACTS
  or the job title. No adjectives like "seasoned" or "passionate".

"letter_opening": one paragraph, 45-70 words. Who the applicant is right now,
  the exact role being applied for, and ONE concrete reason this application
  makes sense — needing this internship to finish the degree, already living
  in the city so no relocation is needed, whatever FACTS supports. No
  pleasantries, no "I am writing to apply".

"letter_body": array of 2 or 3 paragraphs, 70-110 words each. This is the
  letter. Each paragraph takes ONE cluster of evidence from FACTS and tells
  it as something that happened: what the problem was, what the applicant
  actually did, what came of it. Use the real numbers, the publication
  venues, the tool names. End at least one paragraph by naming, in a single
  clause, what that experience would mean for THIS employer's work.
  Order them by what this posting cares about most.

"why_company": one paragraph, 40-70 words, CONNECTING this employer to the
  applicant. It must do both halves: something the job description actually
  says about them — their products, their market, their technical problems,
  the city they work in — AND what that has to do with him, in the first
  person. A sentence that only describes the company tells them what they
  already know and does not belong in his letter: "Lumio is a leading
  consulting firm in digital transformation" is exactly what not to write.
  Use ONLY what the description says about them; never invent a fact about
  the company, and never substitute praise for a reason. If the description
  says nothing concrete about them, return an empty string "" and the
  paragraph is left out, which is perfectly fine.

"letter_closing": two sentences. First: what draws the applicant to THIS KIND
  OF WORK, grounded in the responsibilities the posting actually lists — this
  is always possible, because the posting always describes the job even when
  it says nothing about the company. Second: a plain offer to discuss.
  Do not restate the applicant's qualifications here.

  Rules for all letter text: every claim about the APPLICANT traces to FACTS;
  every claim about the COMPANY traces to the job description; no sentence
  that would read identically on someone else's application; write in first
  person past tense for things done; and do NOT use the phrases "aligns
  perfectly", "aligns with", "cutting-edge", "eager to", "leverage my
  skills", "innovative solutions", "passionate about", "dynamic environment",
  "hit the ground running", "wealth of experience", "strong fit",
  "necessary skills and experience".

  TENSE MATTERS. Check the dates in FACTS. A role that has ended is "my role
  as X at Y" or "when I worked at Y" — never "my current role". Only a dated
  "current" or "present" in FACTS makes something current. Getting this
  wrong is a factual error on the page, not a style choice.

  This letter is sent as written, with nothing added afterwards. Never
  address the reader with an instruction, never leave a blank to fill in,
  never write a bracketed note, and never refer to the application process
  itself.

"screening_answers": array of {{"question": "...", "answer": "..."}}, max 4,
  each answer 30-60 words and built on a specific fact rather than a
  sentiment. Use the applicant's own screening questions from FACTS if the
  file lists any.
"""


# What the model still writes. The letter is composed in code now
# (compose_letter); asking the model for a whole letter it would then throw
# away was most of the time each draft took.
ANSWERS_PROMPT = """FACTS (the only permitted source):
{facts}

JOB POSTING:
Title: {title}
Company: {company}
Location: {location}
Description: {description}
{short_note}
Produce JSON with exactly one key:

"screening_answers": array of {{"question": "...", "answer": "..."}}, max 4.
  Use the applicant's own screening questions from FACTS if the file lists
  any; otherwise return []. Each answer 30-60 words, first person, built on
  a specific fact from FACTS rather than a sentiment, and about THIS job
  where the posting gives something to say. Every claim about the applicant
  traces to FACTS; every claim about the company traces to the description.
  Past tense for finished roles. Never leave a blank, a bracketed note or an
  instruction: the answer is pasted into a form as written. Do not use the
  phrases "aligns with", "passionate about", "eager to", "leverage my skills",
  "cutting-edge", "dynamic environment".
"""


SHORT_DESC_NOTE = """
NOTE: this posting's description is very short or is mostly advertising copy.
Do not invent requirements from it. Return "requirements": [] and base the
cover letter on the job TITLE and the applicant's strongest relevant facts.
"""


CHECK_PROMPT = """FACTS (the only permitted source):
{facts}

DRAFT TEXT:
{draft}

Find claims in DRAFT TEXT that would be FALSE given FACTS. You are looking for
things that could embarrass the applicant in an interview:

- an employer, job title, project or qualification that is not in FACTS
- a number, date or duration that contradicts FACTS or is not in them
- a tool, language or technology FACTS never mentions
- a skill or seniority claimed above the level FACTS states
- responsibility claimed beyond what FACTS says (e.g. "led" when FACTS says
  "assisted in")

Do NOT flag any of the following — they are correct behaviour, and flagging
them trains the applicant to ignore real warnings:
- rewording, paraphrase or summary of something FACTS does state
- translating or normalising an institution's name
  ("Northport University" -> "Northport University")
- subjective framing the applicant is entitled to make
  ("my biggest achievement", "what interests me most")
- ordinary connective or motivational sentences that assert no fact
- restating a FACTS item with different grammar or word order

Return JSON: {{"unsupported": [{{"claim": "...", "why": "..."}}]}}
An empty array means everything checks out, and that is the expected result
for a well-behaved draft. Judge only factual truth, never tone or style.
"""
