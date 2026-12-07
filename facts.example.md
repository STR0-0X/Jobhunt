# Facts file

The ONLY source the drafter is allowed to use. Nothing outside this file can
appear in a CV, cover letter or screening answer, and a final check removes
any sentence that claims something this file does not say.

This is an EXAMPLE for an invented person. start.bat copies it to facts.md
the first time it runs: replace every line with your own. Lines containing
**TODO** are ignored until you fill them in.

---

## identity

name: Alex Morgan
email: alex.morgan@example.com
phone: (+39) 000 000 0000
address: Via Example, 1
postal_code: 34100
city: Northport
country: Italy
timezone: CET (UTC+1)
headline_tag: M.Sc. Computer Science · Data Engineering
credential: M.Sc. Computer Science candidate, Northport University
linkedin: TODO
github: TODO
portfolio: TODO

## summary

- Master's student in Computer Science with experience in data engineering and analytics
- Background in building data pipelines and dashboards for small businesses

## experience

<!-- Each ### entry can carry a "tools:" line. It is not a bullet; it renders
     as a "Tools:" line under the entry on the CV, and it is what lets the
     matcher connect a posting to the right entry. A tool here is only ever
     claimed for its own entry. -->

### Data Engineering Intern — Example Logistics Srl (03/2024 – 09/2024, Northport, Italy)
- Built daily ETL jobs that loaded shipment data from CSV exports into PostgreSQL
- Wrote SQL reports that replaced a weekly manual spreadsheet
- Assisted in migrating the reporting dashboards to Metabase
- tools: Python, Pandas, SQL, PostgreSQL, Airflow

### IT Support Assistant — Example University Library (10/2022 – 02/2024, part-time, Northport, Italy)
- Handled first-line support tickets for staff and students
- Maintained the inventory database of loaned laptops
- tools: Windows, Linux, SQL

## skills

### Programming
- Python
- SQL
- JavaScript

### Data
- Pandas
- PostgreSQL
- Airflow
- Metabase

### Tools and platforms
- Docker
- Git/GitHub
- Linux

## education

### M.Sc. Computer Science — Northport University (10/2023 – current, Northport, Italy)
- Data engineering specialization
- Coursework in Databases, Distributed Systems and Machine Learning

### B.Sc. Computer Science — Example University (09/2019 – 07/2023, Example City)
- Graduated with 105/110

## publications

<!-- Optional. Same shape as an experience entry:
### Paper title — Venue (year)
- what you did
- tools: ... -->

## languages

- English — C1
- Italian — B2

## projects

### Bike-share forecaster — personal project (https://github.com/example/bike-forecast)
- Built a model that forecasts hourly bike-share demand from weather and calendar data
- Served the forecasts through a small FastAPI app in Docker
- tools: Python, Scikit-learn, FastAPI, Docker

## constraints

- remote_only: false — open to remote, and to on-site work in Northport
- currently enrolled in a master's at Northport University
- hours_available: TODO
- earliest_start: TODO
- notice_period: TODO
- contract_types: TODO

## ats

<!-- What application forms ask. fill.bat reads these. A TODO line is left
     for you to answer on the form. -->

first_name: Alex
last_name: Morgan
email: alex.morgan@example.com
phone_country_code: +39
phone: 000 000 0000
address_line1: Via Example, 1
city: Northport
postal_code: 34100
country: Italy
linkedin_url: TODO
github_url: TODO
portfolio_url: TODO

current_title: Master's student in Computer Science
current_employer: Northport University
years_experience: TODO
highest_degree: Master's degree (in progress)
school: Northport University
field_of_study: Computer Science
graduation_year: TODO

work_authorization: TODO — where you may work without sponsorship
requires_sponsorship: TODO
authorized_to_work_in: TODO — countries, e.g. Italy
willing_to_relocate: TODO
notice_period: TODO
earliest_start_date: TODO
desired_salary: TODO
how_did_you_hear: Company careers page

<!-- authorized_to_work_in: a form asking "authorized to work in <country>?"
     gets Yes for a country listed here and No for any other; "will you need
     a visa for <country>?" the opposite. Questions about the EU as a whole,
     or that name no country, are left for you.

     desired_salary: left as TODO, fill.bat types the bottom of the range
     the posting advertises, and leaves the box empty when it gives none. -->

## screening_answers

<!-- Optional: your own answers, used word for word wherever a form asks the
     same thing. Questions with no answer here are composed from your record.

- Question: Why are you interested in this role?
  Answer: ... -->
