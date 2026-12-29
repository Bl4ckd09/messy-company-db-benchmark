# Where the ontology comes from

- Codes and columns: the 1999 guide by Petr Berka and Marta Sochorova, https://web.archive.org/web/2016/http://lisp.vse.cz/pkdd99/Challenge/berka.htm, and BIRD's column notes in `data/bird/*.csv`.
- `trans.type` VYBER is in neither source. We checked 9,597 of its 16,666 rows, those where one transaction per day makes the balance clear. The balance fell by the amount in all of them.
- Currency: BIRD's notes say US dollars. We use koruna, because it is a Czech bank and some BIRD questions say koruna or CZK.
- Loan status date: every A and B loan had reached its end date by 1998-12-31, and no C or D loan had.
- Links between tables, text columns, blanks and NULLs: checked against the database on 2026-12-22.
