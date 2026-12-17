# PL-PPP-Validity

Temporal validity of advice on plant protection products. The data cover Poland only.

The name has three parts:

- **PL**: Poland, the only market covered.
- **PPP**: plant protection products, such as herbicides, fungicides, and insecticides. The abbreviation is common in EU documents.
- **Validity**: whether a product may still be sold or used on a given date.

| Path | Content |
|---|---|
| `data/raw/` | original files of the Polish register of plant protection products |
| `data/pl-ppp-validity-register.sqlite` | products and their validity dates |
| `data/pl-ppp-validity-status-questions.csv` | 300 status questions with answers |
| `data/pl-ppp-validity-forum.sqlite` | public forum posts, selected questions, and reviewers' decisions |
| `data/pl-ppp-validity-results.sqlite` | model answers (added after the experiment) |
| `src/` | code and tests |

## Replication
Python 3.11 or newer. On Windows the interpreter is `.venv\Scripts\python`.
```
python -m venv .venv
.venv/bin/python -m pip install -e "src[dev]"
.venv/bin/python -m agrifact.build_db           # register database
.venv/bin/python -m agrifact.status_questions   # the same 300 questions (fixed seed)
.venv/bin/python -m agrifact.paper_stats        # figures used in the paper
.venv/bin/python -m pytest src
```
### Experiment
The answers of the models are stored in `data/pl-ppp-validity-results.sqlite.gz`. Unpack the file before computing the scores: `gunzip -k data/pl-ppp-validity-results.sqlite.gz`.

Put the keys `OPENAI_API_KEY`, `GEMINI_API_KEY`, and `BLIXILD_API_KEY` in a file named `.env`. Requests are paid; the program stops before the total cost reaches its limit, set in `experiment.py`.
```
.venv/bin/python -m agrifact.experiment pilot   # 20 questions
.venv/bin/python -m agrifact.experiment full    # all questions; can be interrupted and continued
.venv/bin/python -m agrifact.experiment repeat1 # 40 of the questions again
.venv/bin/python -m agrifact.experiment repeat2
.venv/bin/python -m agrifact.experiment cost
.venv/bin/python -m agrifact.evaluate pilot
.venv/bin/python -m agrifact.compare pilot      # tests and confidence intervals
.venv/bin/python -m agrifact.removals           # when products without an end date left the register
.venv/bin/python -m agrifact.stability          # agreement between the full run and the repeated questions
.venv/bin/python -m agrifact.paper_results      # tables and figure for the paper
```

`agrifact.collect` reads the forum again and `agrifact.screen` selects candidate questions. The forum changes over time and the selected questions are frozen, so use the stored database to repeat the results.

## License
| Material | License |
|---|---|
| Code in `src/` | MIT, see `LICENSE` |
| Our data: status questions and answers, selection decisions, labels, manual checks, model answers, and scores | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), see `LICENSE-DATA` |
| Forum posts, including the questions quoted from them in the forum and results databases | not covered; the rights remain with their authors |
| Register files in `data/raw/` and the register entries in the databases | not covered; public information of the Polish ministry responsible for agriculture |

The forum posts are included only so that the study can be replicated.
