# Schema files

| File | Use |
|---|---|
| `DOCTYPE_CATALOG.md` | Human list of all 341 DocTypes by module |
| `doctype_index.json` | Names grouped by module |
| `doctypes.json` | Full field lists — recreate tables in any database |

Each DocType in `doctypes.json` has: `name`, `module`, `istable`, `issingle`, `is_submittable`, `autoname`, `fields[]` (`fieldname`, `label`, `fieldtype`, `options`, `reqd`).

Skip fieldtypes: Section Break, Column Break, Tab Break, HTML, Heading, Button when creating SQL columns.

Frappe types → typical SQL:

- Data, Small Text, Text, Long Text, Text Editor → text/varchar
- Int, Check → integer
- Float, Currency, Percent → decimal
- Date, Datetime, Time → date/datetime
- Link → varchar FK (`options` = other DocType)
- Table → child table (separate table with `parent`, `parenttype`, `parentfield`)
- Select → varchar (`options` = newline-separated values)
- Dynamic Link → varchar (doctype name in another field)
