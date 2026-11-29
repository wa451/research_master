# Generation continuation and compact direct input

The 2026-11-29 decision adopts the compact LLM-only representation for Full and Strict. A segment header is `YYYY-MM-DD,HH:MM:SS`. Each following row is `HH:MM:SS,state,kind`, where a decimal state is the corresponding 状態 ID, `O` is その他, `C` is carry-in and `S` is an observed state. A new header starts a new continuous segment. The time band is identified by the request. The prompt includes this legend and the state table. Segment boundaries, gaps, timestamps and ordering remain represented. The encoder verifies an exact decoding round trip before use.

Once a received response and its failure have been durably recorded, invalid JSON, invalid schema, unknown IDs, output limits and missing text leave that request failed and permit the remaining independent requests in the same generation invocation to proceed. No format-triggered resend occurs. A provider stop, unknown delivery, inconsistent contract, corrupted checkpoint or storage failure stops processing. `generation_failures.json` lists failures, while `generation_status.json` records separately whether all planned cells were processed and whether they succeeded. A failed run has no complete merged output and cannot establish formal completion. The generation-only evaluation-7 grid runner catches only the dedicated incomplete-generation exception and revalidates the release, contract, request, run status, responses and absence of pending records before continuing to another condition. Other exceptions stop the grid. Its batch status distinguishes processing completion and generation success. The generic dashboard batch retains its existing stop-on-failure behavior.

Offline measurement used Aruba's 28 existing K/h input conditions and four bands. The current production encoder and decoder reproduced every pre-shortening segmented series exactly. Estimates are `ceil(1.1 * UTF-8 bytes of serialized Bedrock messages) + 32`; they are neither a measured model token count nor a proven bound. The following are maximum full message sizes over the 28 conditions, including prompt and table.

| Route | Band | Bytes before | Bytes after | Estimated tokens before | Estimated tokens after |
|---|---|---:|---:|---:|---:|
| Full direct | Morning | 315905 | 125959 | 377660 | 149880 |
| Full direct | Daytime | 672346 | 260808 | 802742 | 309213 |
| Full direct | Night | 436055 | 171327 | 521026 | 203518 |
| Full direct | Midnight | 67154 | 31850 | 80928 | 38658 |
| Strict direct | Morning | 312437 | 122490 | 373756 | 145974 |
| Strict direct | Daytime | 668878 | 257339 | 798838 | 305307 |
| Strict direct | Night | 432583 | 167854 | 517117 | 199608 |
| Strict direct | Midnight | 63688 | 28383 | 77026 | 34754 |

For K=10, h=0 Full Daytime, bytes decreased from 421231 to 160049 and estimated tokens from 502337 to 189548. These are local, provisional condition inputs rather than a new formal release. The models share the same representation, but their exact tokenization and request limits remain unverified. The local configuration specifies `us.openai.gpt-5.6-sol` and `us.anthropic.claude-fable-5`, region `us-east-2`, temperature unset and maximum output 8192. The `us.` identifiers are passed as model IDs. Whether they are supported inference profiles, their regional availability, model context limits and Bedrock request limits require external documentation. None was queried during this work.

The corresponding maximum proposed-method sizes in Morning, Daytime, Night and Midnight are respectively 56772, 68876, 55982 and 17896 bytes for Full, and 57717, 69821, 56923 and 18843 bytes for Strict. These prompts do not use the compact direct input. The estimates are 71645, 87187, 70627 and 21856 for Full, and 74221, 89763, 73199 and 24435 for Strict.
