# Licence for the benchmark material

The [MIT licence](LICENSE) covers the code, the CI files and everything in `synthetic/`.

These files are adapted from [BIRD Mini-Dev](https://github.com/bird-bench/mini_dev) and are shared under [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/):

- `QUESTIONS.md` and `QUESTIONS_v1.md`
- `answers.json`
- `ONTOLOGY.md`, `ONTOLOGY_DISGUISED.md` and `disguise.json`
- `SOURCES.md`
- `runs/`, `blind/refusal/`, `blind/runs/`, `blind/owner/`, `blind/gaps/`, `blind/drafts/` and `blind/evidence/`

`QUESTIONS.md` lists the changes made to the BIRD questions. BIRD's authors have not endorsed this project.

## The bank data

The database is not in this repository. Petr Berka and Marta Sochorova prepared the data for the PKDD'99 Discovery Challenge. The archived [challenge page](https://web.archive.org/web/2016/http://lisp.vse.cz/pkdd99/chall.htm) and [data guide](https://web.archive.org/web/2016/http://lisp.vse.cz/pkdd99/Challenge/berka.htm) do not state a licence. BIRD distributes its copy under CC BY-SA 4.0.

Because the original terms are unclear, the agent transcripts are left out. Some of them contain rows for individual accounts. `runs/` and `blind/runs/` keep the final SQL and final result of every run, except the results of refusal questions 104, 110, 112 and 113, which list individual accounts.
