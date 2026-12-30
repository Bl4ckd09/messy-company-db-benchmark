-- Monthly new accounts by region
SELECT substr(a.open_dt, 1, 7), d.X4, count(*)
FROM acct_mst a JOIN area_ref d ON d.area_no = a.area_no
GROUP BY 1, 2
ORDER BY 1, 2;

-- Branch district totals
SELECT d.X9, count(a.acct_no)
FROM area_ref d LEFT JOIN acct_mst a ON a.area_no = d.area_no
GROUP BY d.area_no
ORDER BY 2 DESC;

-- Largest districts by population
SELECT X9, CAST(X13 AS INTEGER)
FROM area_ref
ORDER BY 2 DESC
LIMIT 10;

-- Urban share, top ten
SELECT X9, X8
FROM area_ref
ORDER BY X8 DESC, X9
LIMIT 10;

-- District salaries
SELECT X9, X3
FROM area_ref
ORDER BY X3 DESC;

-- Unemployment, 1995 vs 1996
SELECT X9, X14, X7, round(X7 - X14, 2)
FROM area_ref
WHERE X14 IS NOT NULL
ORDER BY 4 DESC;

-- Monthly statement run
SELECT area_no, count(*)
FROM acct_mst
WHERE stmt_cyc = 'OPLATA MIESIECZNA'
GROUP BY area_no;

-- Weekly statement run
SELECT area_no, count(*)
FROM acct_mst
WHERE stmt_cyc = 'OPLATA TYGODNIOWA'
GROUP BY area_no;

-- Second users by branch district
SELECT a.area_no, count(*)
FROM acct_mst a JOIN cust_acct ca ON ca.acct_no = a.acct_no
WHERE ca.role = 'AUTHORISED'
GROUP BY a.area_no;

-- Holders outside branch district
SELECT d.X4, count(*)
FROM acct_mst a
JOIN area_ref d ON d.area_no = a.area_no
JOIN cust_acct ca ON ca.acct_no = a.acct_no AND ca.role = 'HOLDER'
JOIN cust c ON c.cust_no = ca.cust_no
WHERE c.area_no <> a.area_no
GROUP BY d.X4
ORDER BY 2 DESC;

-- Loan approvals by month
SELECT substr(appr_dt, 1, 7), count(*), sum(amt)
FROM credit
GROUP BY 1
ORDER BY 1;

-- Paid off loans
SELECT a.area_no, count(*), sum(c.amt)
FROM credit c JOIN acct_mst a ON a.acct_no = c.acct_no
WHERE c.st_cd = 'M'
GROUP BY a.area_no;

-- Live loans in arrears
SELECT a.area_no, count(*), sum(c.amt)
FROM credit c JOIN acct_mst a ON a.acct_no = c.acct_no
WHERE c.st_cd = 'R'
GROUP BY a.area_no
ORDER BY 2 DESC;

-- Loan book, 1998 close
SELECT st_cd, count(*), sum(amt)
FROM credit
GROUP BY st_cd;

-- Net movement by month
SELECT substr(entry_dt, 1, 7),
       sum(CASE WHEN dir_cd = 'WPLYW' THEN amt
                WHEN dir_cd IN ('WYDATEK', 'WYPLATA') THEN -amt END)
FROM ledger
GROUP BY 1
ORDER BY 1;

-- Cash paid in
SELECT substr(entry_dt, 1, 7), count(*), sum(amt)
FROM ledger
WHERE dir_cd = 'WPLYW' AND mode_cd = 'WPLATA'
GROUP BY 1
ORDER BY 1;

-- Pension credits
SELECT substr(entry_dt, 1, 7), count(*), sum(amt)
FROM ledger
WHERE dir_cd = 'WPLYW' AND purp_cd = 'EMERYTURA'
GROUP BY 1
ORDER BY 1;

-- Statement fees
SELECT substr(entry_dt, 1, 7), count(*), sum(amt)
FROM ledger
WHERE purp_cd = 'USLUGI'
GROUP BY 1
ORDER BY 1;

-- Overdrawn at December close
WITH latest AS (
    SELECT acct_no, bal,
           row_number() OVER (PARTITION BY acct_no ORDER BY entry_dt DESC, entry_no DESC) AS rn
    FROM ledger
    WHERE entry_dt < '1999-01-01'
)
SELECT a.area_no, count(*), sum(l.bal)
FROM latest l JOIN acct_mst a ON a.acct_no = l.acct_no
WHERE l.rn = 1 AND l.bal < 0
GROUP BY a.area_no;

-- Cards issued by tier
SELECT substr(issue_dt, 1, 7), tier, count(*)
FROM plastic
GROUP BY 1, 2
ORDER BY 1, 2;
