# Markdown → question-answering base

Build a local retrieval index over source Markdown, then answer from retrieved
passages rather than model memory. No archive, prebuilt database or bundled model
is required. `scripts/corpus_index.py` is the reference implementation.

## Inputs and source selection

Choose a directory containing source documents, not drafts or generated summaries.
Use the paginated format in `EXTRACT.md`: each page starts with a line matching
`^\{(\d+)\}-{48}$`. The number is the source's page marker; establish whether it
means a zero-based PDF page or a printed page before rendering citations.
Unpaginated Markdown can be indexed as page 0, but needs a different location
convention for reliable citations.

The reference recognises document keys in filenames such as `KEY_…md`, where
KEY is an eight-character uppercase alphanumeric identifier. Use an explicit
document mapping in another implementation if filenames do not follow that rule.
Optionally choose a primary source: other documents then provide support, not
unlabelled substitutes for that source.

## Chunk structurally

1. Split on page markers, preserving the page number.
2. Split each page on blank lines into paragraphs; normalize horizontal whitespace.
3. Preserve paragraphs shorter than **60 characters** by prepending them to the
   next substantial paragraph. At a page's end, append pending short material to
   the current chunk, or retain it as its own chunk.
4. Merge consecutive paragraphs up to a **900-character target**. An oversized
   paragraph stays intact; trailing short material may also exceed the target.
5. Never merge across pages. Store `(path, page, seq, chars, text)`.

These are reference defaults, not universal quality thresholds. The implementation
also removes Arabic harakat and tatweel before indexing; evaluate that normalization
for the corpus language and consult the original page when quoting.

## Build the index

SQLite FTS5 is sufficient for the baseline; embeddings are optional:

```sql
create table chunks(id integer primary key, path text, page int, seq int,
                    chars int, text text);
create virtual table chunks_fts using fts5(
  text, path unindexed, page unindexed, cid unindexed,
  tokenize = "unicode61 remove_diacritics 2");
```

Insert matching chunk IDs into both tables. Track document SHA-256 values to
rebuild changed documents. Keep databases and model caches out of Git.

From the repository root, with `CORPUS` set to the selected source directory:

```bash
./.venv/bin/python scripts/corpus_index.py build "$CORPUS" --no-vectors
./.venv/bin/python scripts/corpus_index.py stats --db "$CORPUS/.index/corpus.sqlite"
./.venv/bin/python scripts/corpus_index.py search "example question" \
  --db "$CORPUS/.index/corpus.sqlite" --mode fts -k 5 --context
```

The lexical path uses Python's standard library with SQLite FTS5. Omitting
`--no-vectors` requires the declared embedding dependencies and a supported model.
Use a fresh index when changing embedding configuration or the source inventory;
the reference's unchanged-file shortcut is not a complete index migration system.

## Retrieve and answer

- Extract Unicode word tokens, quote them, and combine with **OR**, not implicit
  AND. The reference uses the first six characters as a prefix for long tokens:
  a lightweight inflection heuristic, not linguistic stemming.
- Rank lexical matches with FTS5 BM25. Retrieve a wide candidate pool before
  selecting a primary source; the reference uses `max(6 * k, 120)` in that mode.
  A finite global pool can still omit a relevant source: search that source
  separately if source coverage must be guaranteed.
- With `--primary "$PRIMARY"`, separate primary hits before selecting the final
  results. Label support-only results explicitly. For strict-source answering,
  reject all returned paths outside the chosen source; do not rely solely on a
  support-count option.
- Deduplicate by `(path, page)`. Optional vector retrieval, fusion and stronger
  embedding re-scoring may improve ranking; they do not establish factual support.
- Answer only what the retrieved passages establish. If evidence is absent,
  abstain. Do not complete missing facts from memory.
- Cite each factual paragraph with its source path and page marker. The reference
  prints `path#pN`. Distinguish that marker from the document's printed folio.
- Quote faithfully, mark omissions, and check the original page when extraction
  or normalization could alter the quotation.

## Optional screenshot input

Capture the question region using the desktop's screenshot tool. OCR clean text
with `tesseract image.png stdout -l rus+eng --psm 6`, selecting languages as needed.
Check uncertain words before searching. Use the OCR text as a query, then present
an evidence-based answer, not merely a hit list. Photo/complex-script OCR may need
another tool; verify it rather than assuming a vision model copied text exactly.

## Acceptance checks

Use a small synthetic corpus before indexing private documents:

| Check | Required result |
|---|---|
| Short heading followed by a paragraph | Heading survives in the chunk |
| Two marked pages | No chunk crosses their boundary |
| Known primary-source answer | Correct source/page is retrieved |
| Answer present only in support | Support is labelled; no invented primary citation |
| Query absent from all sources | No evidence, not a confident answer |
| Several matching paragraphs on one page | Final hits are page-deduplicated |
| Unchanged rebuild | No documents rewritten |
| Every answer citation | Resolves to the retrieved source passage |

Verify page coverage against the originals using `EXTRACT.md`; a chunk count alone
does not prove extraction completeness. Treat this manual as the procedure and the
script as a reference: investigate any disagreement instead of silently assuming
either is correct.
