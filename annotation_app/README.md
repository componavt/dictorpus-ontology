# Local expert annotation

Run from the repository root with Python 3.10 or newer:

```sh
python -m pip install -r annotation_app/requirements.txt
python -m streamlit run annotation_app/app.py --server.address 127.0.0.1 --server.port 8501 --browser.gatherUsageStats false
```

In the existing project environment, `./annotation_app/run.sh` starts the app directly. The script accepts `ANNOTATION_PYTHON` and `ANNOTATION_PORT` overrides.

The app opens at http://127.0.0.1:8501. It reads the frozen experiment protocol and category catalog from the local workspace. The default response database is `veplex.work/annotation/reviews.sqlite3`, which is covered by the repository's existing ignore rule.

Use keys 1–5 to rate the highlighted category: unreviewed, fits, partial, does not fit, unclear. The digits appear in the corners of the rating buttons. Down/Up arrows move to the next/previous category and scroll it into view. Clicking a category also makes it active. Shortcuts are disabled while typing in text fields or using selection inputs. Ratings save automatically; completing the card still requires the completion button.

Each category can be preserved and proposed as a child of a supercategory. The editable dropdown searches existing category names by case-insensitive substring as you type and accepts a new name with Enter. An exact name match resolves to an existing category. A separate checkbox proposes assigning the current sememe to the parent. The original category assessment remains independent. These are review proposals; the frozen catalog is not modified. JSON includes the `supercategory` object per category, and CSV includes a JSON-encoded `supercategory` column. Its fields are `enabled`, `target` (existing ID or new name), `parent_id` (null for a new category), `name`, and `assign_sememe`. When disabled, retained fields are inactive draft values.

Override paths after Streamlit's argument separator:

```sh
python -m streamlit run annotation_app/app.py --server.address 127.0.0.1 --browser.gatherUsageStats false -- --protocol /path/to/protocol.json --catalog /path/to/groups.tsv --database /path/to/reviews.sqlite3
```

The equivalent environment variables are `ANNOTATION_PROTOCOL`, `ANNOTATION_CATALOG`, and `ANNOTATION_DATABASE`.

Answers in adjacent `expert-answers-*.json` files are imported once per dataset and card. Their original records are preserved. New edits do not rewrite the frozen inputs. Every edit is committed to SQLite with a revision record. Completing a card is explicit. A conflicting edit from another browser session requires reloading the card.

The experiment view hides retrieval ranks. Discussion mode reveals retrieval evidence for completed cards. Categories added through catalog search retain that origin in the response. Changes to category definitions are recorded as proposals. The app supports multiple applicable categories, conditional acceptance, per-source assessments when a card contains an example, and JSON/CSV downloads.

Copy the SQLite database while the app is stopped to move answers to another computer. JSON downloads include the dataset fingerprint, category definitions, current responses, and revision metadata. CSV exports contain one row per assessed or offered category. The revision history remains in SQLite.
