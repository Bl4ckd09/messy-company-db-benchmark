# Reporting desk | 16 December 1996

Start with the branch totals from last month. If your district numbers don't match, check which side of the account link you took the district from. The district on the account is the branch district. The one on the customer record is where the customer lives. Use the account district for the branch return, even when the customer lives elsewhere.

Use `cust_acct` to get from an account to its holder. `HOLDER` is the person whose name goes on the return. Every account also has an `AUTHORISED` user. Do the account count before bringing in the names. Otherwise you'll be counting people instead of accounts.

On the ledger, `WPLYW` is money in. Amounts are stored unsigned, so keep the direction in the extract if anyone is going to add up net movement. The balance on each row is the balance before that transaction. Leave the standing orders out of the cash totals. They're instructions, and the ledger is where you look for payments that went through.

Loan terms are recorded in years. If someone asks for the loan book, get them to say which month they want before you start. Keep the status letters on the working copy. The printed summary can leave them off.
