# An optional open model on your computer

DPDP Guard decides every result with fixed rules. A small open model can stand beside them and suggest what a column, a
free text or a part of a privacy notice may be about. **It is off until you install it.** Without it every result is
exactly the same as with it; only the suggestions are missing.

## What it adds

| Where | What it suggests | How it reads in a report |
|---|---|---|
| A column that no rule knows | The kind of data its values look like: a person's name, an address, caste, religion, gender, marital status, blood group, illness, job, education, place of work, income or age (when they are written with words) | "A model on this computer suggests, from the values: a person's name. A person should look." |
| A column with free text | The delicate facts that at least two of its texts speak about: health, pregnancy, disability, mental health, caste or tribe, religion, politics or a union, sexual orientation, a crime or a police case | "A model on this computer suggests that 5 of 40 texts speak about health. A person should look." |
| A column whose values say nothing | What its name says | "A model on this computer suggests, from the column's name: a phone number. A person should look." |
| A privacy notice | Where a statement seems to stand that no rule found | "Who gets the data: about 25% down the notice (section 3)" |

You see the suggestions in the Data map, beside the questions about your tables, beside the checks on a privacy notice, and
in the PDF. The report also says how many columns the model looked at.

## What it never does

- It never makes a check Failed or Passed, never hides a result, and never changes a count or a score.
- It never sends anything. There is no network during its work and no cloud. Texts are read in memory and forgotten.
- It never stores or shows a value: only the kind of data, the place and how many texts.
- It never takes time from the rules. It starts when they have finished, for at most 60 seconds in a database or folder and
  30 seconds on a website. What it had no time for is said in the report.

## Install it

It needs 57 MB on the disk and an internet connection once. In Windows PowerShell, from the project folder:

```powershell
.\.venv\Scripts\python -m pip install "onnxruntime>=1.20" "tokenizers>=0.21,<1"
```

```powershell
.\.venv\Scripts\dpdp-guard models install indic-e5-small
```

Then start the app again and scan. On Linux or macOS leave out `.\.venv\Scripts\`. If `dpdp-guard models check` says
that the model does not start on Windows, install Microsoft's free Visual C++ Redistributable and try again.

The two files come from huggingface.co in one fixed version, and each is compared with the checksum in
`src/dpdp_guard/models.yaml`. A file that is not exactly the one we tested is deleted. They are plain numbers and a word
list: no program of the model's maker is downloaded or run. A computer without internet: copy the folder `data/models` from
another computer.

| To | Do this |
|---|---|
| See what is offered and installed | `dpdp-guard models list` |
| Compare the files with their checksums again, and see whether it works on this computer | `dpdp-guard models check` |
| Switch it off for a while | `$env:DPDP_MODELS_OFF = "1"`, then start the app from the same window |
| Keep it in another folder | `$env:DPDP_MODELS = "D:\models"` before you install it, and before you start the app |
| Remove it | `dpdp-guard models remove indic-e5-small` |

## Which model it is

| | |
|---|---|
| Name and version | [cidcodes/indic-e5-small](https://huggingface.co/cidcodes/indic-e5-small), version `ffd733c5a6bf7176ac423d683da51a1fae3462a8` |
| Licence | MIT. Read on 25 December 2026 on its page: "license: mit" at the top and the part "Data and licenses" |
| Made from | intfloat/multilingual-e5-small, MIT, read on its page on the same day |
| The texts it learned from | Public collections under CC BY 4.0, named on its page |
| Languages | English, Hindi, Bengali, Tamil, Telugu, Malayalam, Marathi, Gujarati, Kannada, Punjabi, Odia, Assamese, Urdu and Nepali, in their own script and in Latin letters |
| Size | 52.7 MB for the model and 4.7 MB for its word list |
| Speed | About 10 thousandths of a second for a text on one core; up to four texts at the same time |
| Memory | About 180 MB while it works |
| Runs with | onnxruntime (MIT) and tokenizers (Apache-2.0). No PyTorch |

It turns a text into 384 numbers. What the numbers mean for DPDP Guard was taught with short made-up texts, and the result is
a small table of weights: `src/dpdp_guard/model_lessons.json`.

## How well it works

Measured on made-up texts, and on the real column names of 20 public systems that were never used for teaching. "Rules" is
DPDP Guard without the model. "Found" counts what is there. A false alarm speaks where there is nothing. Hinglish is Hindi in
Latin letters.

**A sentence of a privacy notice** (12 kinds of statement, 14 languages, 633 texts)

| Language | Rules: found | Rules: right when they speak | Model: found | Model: right when it speaks | False alarms, rules | False alarms, model |
|---|---|---|---|---|---|---|
| English | 32% | 66% | 70% | 95% | 13 of 86 | 2 of 86 |
| Hinglish and Indian scripts | 5% | 75% | 87% | 99% | 1 of 182 | 0 of 182 |

**A delicate fact in one text** (9 kinds, 489 texts; a report speaks only when two texts of a column agree)

| Language | Rules: found | Model: found | False alarms, rules | False alarms, model |
|---|---|---|---|---|
| English | 12 of 84 | 29 of 84 | 5 of 85 | 1 of 85 |
| Hinglish | 3 of 51 | 20 of 51 | 2 of 51 | 0 of 51 |
| Indian scripts | 0 of 109 | 63 of 109 | 0 of 109 | 0 of 109 |

**What a column holds, from its values** (327 columns with a name that says nothing)

| Column | Rules: found | Rules and model: found |
|---|---|---|
| Names of people, Latin letters | 9 of 30 | 27 of 30 |
| Names of people, Indian scripts | 0 of 13 | 12 of 13 |
| Addresses, Latin letters | 4 of 7 | 6 of 7 |
| Addresses, Indian scripts | 0 of 5 | 5 of 5 |
| Lists such as caste, gender, illness or job, Latin letters | 4 of 22 | 17 of 22 |
| The same lists, Indian scripts | 0 of 7 | 6 of 7 |
| False alarms on columns that are not personal | 8 of 167 | 8 of 167 |

The same columns with clear names: names of people 12 of 43 without the model and 41 with it, addresses 8 and 12 of 12, lists
8 and 21 of 29. False alarms 10 and 14 of 167: a vendor's name, a city and a medicine were among the new ones.

**What a column is, from its name** (665 real names; 82 clearly personal, 486 clearly not, the others can be argued about)

| | Found | Wrong kind | False alarms |
|---|---|---|---|
| Word lists | 33 of 82 | 1 | 5 of 486 |
| Word lists, then the model | 57 of 82 | 2 | 11 of 486 |

All 665 names were read a second time without the first answers, by the same reader. The picture stayed the same: the lists find
33 of 79 with 6 of 498 false alarms, the lists and the model 54 of 79 with 12.

## What is still weak

- **It is a suggestion, and some are wrong.** A person must look. That is why no result depends on it.
- **English notices.** Three of ten statements are missed, most often how to see one's data, what the data is used for, and
  how to have it deleted. What the data is used for is never pointed out: the model was wrong about it too often.
- **Names inside sentences.** Mostly not seen: the model judges the column as a whole.
- **One delicate fact among many texts.** Two texts must speak about it, and only the first 40 different texts of a column
  are read. Rare facts are missed.
- **Texts about health that are not about a person,** such as surveys, articles or a list of medicines, can look like
  health data.
- **Columns of plain numbers** such as age or salary get no suggestion from their values.
- **Short names of columns** such as `f_1` or `val2` say nothing, and three of ten clearly personal names are missed.
- **Languages.** Nine official languages were not part of its training: Bodo, Dogri, Kashmiri, Konkani, Maithili, Manipuri,
  Sanskrit, Santali and Sindhi. Names in Manipuri script were missed. Nobody who grew up with each of the languages has checked
  the made-up texts yet.
- **The test texts and the teaching texts come from few authors.** Your data can look different.

## For developers

The teaching texts are in `bench/teach`; all of them are made up. The weights in `model_lessons.json` were learned from them
and from two practice exams that are not kept in this repository. For the numbers above, each text of a notice and each
delicate fact was marked by weights that had seen neither its language nor a text of like meaning.

Teach again (about half a minute, the model must be installed):

```bash
python -m bench.teach.build --notices NOTICES.json --facts FACTS.json
```

Let the model sit an exam. The answers in the file are thrown away before the model sees a question:

```bash
python -m bench.exams.notices QUESTIONS.json ANSWERS.json
```

The other three are `bench.exams.facts`, `bench.exams.values` and `bench.exams.names`; each explains its form with `--help`.

A new version of the model, or another one, is a new entry in `models.yaml` with its own weights: teach it, test it beside
the old one, and only then change the entry. Weights belong to one exact version, and a test checks that.
