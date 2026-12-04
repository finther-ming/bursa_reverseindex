# bursa_reverseindex

Arranges the crawled Bursa Malaysia attachments (PDF, Word, Excel) into one folder per company:

    bursa_rawfiles/
      companies/<COMPANY NAME>/<CATEGORY>/<YEAR>/<ann_id>_<file_id>_<original filename>
      structured_warrants/<ISSUER>/<WARRANT CODE>/<CATEGORY>/<YEAR>/...
      _UNKNOWN_COMPANY/<CATEGORY>/<YEAR>/<file_id>_<original filename>
      _index/files.tsv      one row per file: where it came from, company, category, year, method, confidence
      _index/entities.tsv   one row per company or warrant with its folder and document count

`CATEGORY` is Bursa's own attachment code (`DS`, `GA`, `FR`, `GM`, `EMTS`, `TEN`, `LIP`, `DMP`, or `_UNCATEGORISED`).
Every file is a hard link to the copy in `bursa_source/mirror`, so the tree costs no extra disk space.

## How a company is found

Bursa serves every attachment as `download?id=<id>&name=EA_<TYPE>_ATTACHMENTS`, and the id counter restarts for
each type, so an id alone is not unique. Each announcement page in `bursa-html-full` names its company and links
to its attachments, so the pipeline works through these sources, strongest first:

| method | how | confidence |
|---|---|---|
| `exact_link` | an announcement links to this id + type + filename | high |
| `exact_link_other_type` | same id + filename under a different type (the folder's type was a guess) | high |
| `link_confirmed_by_text` | several linked announcements; the document text names one of them | high |
| `text_in_time_window` | the text (or OCR of a scan) names a company that announced around the same time | medium |
| `text_anywhere` | the text names one company far more often than any other | medium |
| `llm_read` | the rules were unsure; the local LLM read the text and picked a company, quoting the line that names it | medium |
| `unresolved` | none of the above; the file goes to `_UNKNOWN_COMPANY` | none |

The crawler adds `.bin` to some filenames (`Ann0302.xls.bin`); the match ignores it. An announcement that links the
same id and type under a different filename is not used on its own: those ids belong to unrelated files (Bursa
standard letters and PN21 annexures share ids with other companies' quarterly reports), and a sample of them was
wrong about five times in six. Such a file is named from its text like any other, or by the LLM.

Text scoring counts each company name found in the first pages (longest name wins, `REIT` is read as
`REAL ESTATE INVESTMENT TRUST`). A name followed by `Berhad`/`Bhd` counts most, and a name in the letterhead earns a
bonus. The filename adds weight in two ways: the full name squeezed together (`AstralSupreme`), and short names
(`Tropicana`, `GHLSYS`) learned from filenames of documents whose company is already known from an exact link.
Investment banks and warrant names are left out of the name list, because they appear as advisers and issuers in
other companies' documents.

`validate` hides the links of 1,500 documents whose company is known and guesses it from text and filename alone
(short names are learned without those 1,500). On the last run, 98.5% of the guesses were right and 85.4% of the
documents got a guess; the rest went to `_UNKNOWN_COMPANY`.

## LLM review of the leftovers

Files still `unresolved` can be read by the local LLM on N2
(Qwen3-Next-80B at `http://localhost:8090/v1`). For each file it gets the filename, the category, the first pages
of text (OCR already cached) and a short list of candidate companies: those named in the text or filename, with
hints such as "announced around the same time". The server only lets it answer with a name from that list or
`NONE`, and it must quote the line that names the company. The answer is kept only when the confidence is high or
medium, the quote really is in the text, and the quote names that company. Every answer, kept or not, is stored
in `bursa_work/llm_review.tsv`, so a stopped run carries on where it left off.

    .venv/bin/python -m bursa_reverseindex review-validate   # measure it first on documents whose company is known
    .venv/bin/python -m bursa_reverseindex review            # ask about the leftovers
    .venv/bin/python -m bursa_reverseindex resolve           # applies the kept answers
    .venv/bin/python -m bursa_reverseindex arrange

The model server handles one request at a time and is shared, so other users' requests wait at most one answer
(a few seconds) behind this job.

`review-validate` measured it on 3,000 documents whose company is known from a link, with the links hidden. Where the
rules agreed with the link it agreed with them every time (100 of 100). Where the rules gave up, it answered for 54%
of the documents and 70% of those answers were right; about 90% if a company's former name counts as right (most
misses were renamed companies such as `FBM30ETF`, now `FTSE BURSA MALAYSIA KLCI ETF`). The rest of the misses were
takeover and appendix documents that mostly describe the other party. These answers are still filed under the
company, so treat `llm_read` rows in `_index/files.tsv` as a best guess, not a fact.

## Years

The year is the `Date Announced` printed on the document's own announcement page. A document found only by its
text takes the year of the announcements just before and after it, when they agree; otherwise it goes to `undated`.

## Running on N2

    cd /mnt/SSD2/finther_ming
    git clone https://github.com/finther-ming/bursa_reverseindex.git
    cd bursa_reverseindex

OCR (for scanned PDFs) needs RapidOCR in a virtual environment. N2's system Python has no pip, so borrow the pip
of an existing venv to install into this one:

    python3 -m venv --without-pip .venv
    /mnt/SSD2/finther_ming/bursa/.venv/bin/python -m pip --python .venv/bin/python install rapidocr onnxruntime

Copy the crawler output from ITB-5090-1 (192.168.100.129). N2 has no key of its own for that server, so connect to
N2 with agent forwarding (`ssh -A`) from a machine whose key ITB-5090-1 accepts, then:

    .venv/bin/python -m bursa_reverseindex sync

Then build the tree. Each step writes into `/mnt/SSD2/finther_ming/bursa_work` and can be rerun on its own:

    .venv/bin/python -m bursa_reverseindex index       # parse 2.2M announcement pages and list the mirror
    .venv/bin/python -m bursa_reverseindex validate    # optional: measure text-based naming on known documents
    .venv/bin/python -m bursa_reverseindex resolve     # name every document, write manifest.tsv and resolve_report.txt
    .venv/bin/python -m bursa_reverseindex arrange     # hard-link into /mnt/SSD2/finther_ming/bursa_rawfiles

`all` runs index, resolve and arrange in one go. Text and OCR results are cached in `bursa_work/text`, so a rerun
after the crawler adds files only reads the new ones. `arrange` removes links that the new manifest no longer lists.
Paths and worker count can be changed with `--source`, `--work`, `--output` and `--workers`; `--ocr off` skips OCR.

## Development

    python -m pip install ruff
    git config core.hooksPath .githooks
    python tools/check.py      # ruff, the no-comment check, and the unit tests

`resolution/` decides companies and `arrangement/` builds folders; they only share `manifest.py`, and ruff rejects
an import from one into the other. Calls to external programs live in `system_calls/`.
