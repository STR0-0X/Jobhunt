import argparse
import json
import multiprocessing as mp
import os
import random
import re
import sys
from collections import Counter, defaultdict


from jobhunt import paths
from jobhunt.letters import drafting
from jobhunt.letters import evidence_lines
from jobhunt.letters import factbase
from jobhunt.letters import llm
from jobhunt.letters import phrasing
from jobhunt.letters import prose
from jobhunt.letters import rendering


sys.path.insert(0, paths.HERE)


# ------------------------------------------------------------------ postings
FAMILIES = {
    "data": {
        "titles": ["Data Analyst", "Junior Data Analyst", "BI Analyst",
                   "Analytics Engineer", "Data Engineer", "Product Analyst",
                   "Data Scientist", "Reporting Analyst", "Marketing Analyst"],
        "his": ["Python", "SQL", "Tableau", "Excel", "Pandas",
                "data visualization", "statistical analysis"],
        "theirs": ["dbt", "Snowflake", "BigQuery", "Looker", "Power BI",
                   "Airflow", "Spark", "Databricks", "A/B testing", "R",
                   "Redshift", "Kafka", "Amplitude", "Mixpanel"],
        "duties": ["build dashboards for the product team",
                   "own the weekly revenue reporting",
                   "design A/B experiments with product managers",
                   "maintain our data models in the warehouse",
                   "turn messy data into decisions",
                   "partner with finance on forecasting"],
    },
    "devops": {
        "titles": ["DevOps Engineer", "Site Reliability Engineer",
                   "Junior Systems Administrator", "IT Support Specialist",
                   "Cloud Engineer", "Platform Engineer", "Network Engineer"],
        "his": ["Docker", "Python", "network infrastructure", "ServiceNow",
                "data center operations"],
        "theirs": ["Kubernetes", "Terraform", "Ansible", "AWS", "Azure", "GCP",
                   "Jenkins", "Prometheus", "Grafana", "CI/CD", "Bash",
                   "Active Directory", "Cisco", "VMware", "Linux"],
        "duties": ["keep our clusters healthy and observable",
                   "automate infrastructure with code",
                   "handle tickets and user accounts",
                   "run the on-call rotation",
                   "harden and patch our servers",
                   "migrate services to the cloud"],
    },
    "software": {
        "titles": ["Software Engineer", "Backend Developer", "Python Developer",
                   "Full Stack Developer", "Junior Software Engineer",
                   "Frontend Developer", "Embedded Software Engineer"],
        "his": ["Python", "JavaScript", "C", "C++", "Docker", "Arduino",
                "MATLAB"],
        "theirs": ["TypeScript", "React", "Node.js", "Go", "Rust", "Java",
                   "Spring", "Django", "FastAPI", "PostgreSQL", "GraphQL",
                   "gRPC", "RTOS", "Zephyr", "Vue"],
        "duties": ["ship features end to end",
                   "design and maintain REST APIs",
                   "write firmware for our sensors",
                   "review code and mentor juniors",
                   "improve test coverage and CI",
                   "build internal tools for operations"],
    },
    "ml": {
        "titles": ["Machine Learning Engineer", "AI Engineer", "MLOps Engineer",
                   "Computer Vision Engineer", "NLP Engineer",
                   "AI Training Specialist", "Research Engineer"],
        "his": ["Python", "TensorFlow", "PyTorch", "Scikit-learn",
                "machine learning", "model evaluation", "NLP"],
        "theirs": ["LangChain", "Hugging Face", "MLflow", "Kubeflow", "CUDA",
                   "LLM fine-tuning", "RAG", "vector databases", "ONNX",
                   "SageMaker", "Vertex AI", "Weights & Biases"],
        "duties": ["train and evaluate models for production",
                   "build retrieval pipelines for our assistant",
                   "label and validate training data",
                   "deploy models behind APIs",
                   "run experiments and report results",
                   "optimise inference latency"],
    },
    "security": {
        "titles": ["SOC Analyst", "Security Engineer",
                   "Vulnerability Management Engineer", "Cybersecurity Analyst",
                   "IAM Engineer"],
        "his": ["ServiceNow", "Python", "network infrastructure", "JavaScript"],
        "theirs": ["SIEM", "Splunk", "CrowdStrike", "Qualys", "Tenable",
                   "OWASP", "ISO 27001", "incident response", "threat hunting",
                   "Okta", "Wireshark"],
        "duties": ["triage alerts in our SIEM",
                   "run the vulnerability management lifecycle",
                   "respond to security incidents",
                   "manage identities and access",
                   "write detection rules",
                   "report risk to leadership"],
    },
    "ops": {
        "titles": ["Revenue Operations Analyst", "FinOps Analyst",
                   "Business Analyst", "Operations Analyst", "Financial Analyst",
                   "Sales Operations Analyst"],
        "his": ["Excel", "SQL", "data analysis", "Tableau", "report generation"],
        "theirs": ["Salesforce", "HubSpot", "P&L", "forecasting", "NetSuite",
                   "SAP", "financial modelling", "Looker", "Google Sheets",
                   "pricing analysis"],
        "duties": ["own the P&L for a product line",
                   "build pricing models and simulations",
                   "keep the CRM clean and reported",
                   "find and ship savings across our cloud bill",
                   "support commercial decisions with numbers",
                   "run the monthly close with finance"],
    },
    "consulting": {
        "titles": ["Technical Consultant", "ServiceNow Developer",
                   "Implementation Consultant", "Customer Success Engineer",
                   "Technical Support Engineer"],
        "his": ["ServiceNow", "JavaScript", "remote collaboration",
                "system administration"],
        "theirs": ["Zendesk", "Jira", "ITIL", "SLA management", "REST APIs",
                   "Postman", "Salesforce", "ServiceNow ITOM", "Workday"],
        "duties": ["configure ServiceNow for enterprise clients",
                   "lead customer onboarding calls",
                   "write scripts to automate workflows",
                   "troubleshoot integrations",
                   "document solutions for the knowledge base",
                   "run quarterly business reviews"],
    },
}


COMPANIES = ["Northwind Analytics", "Globex", "Initech", "Umbrella Labs",
             "Hooli", "Pied Piper", "Vandelay Industries", "Soylent Systems",
             "Cyberdyne", "Tyrell Data", "Aperture Science", "Massive Dynamic",
             "Wayne Systems", "Stark Cloud", "Oscorp Digital", "Acme Robotics",
             "Blue Harbor", "Nimbus Health", "Quantum Ledger", "Brightwave"]


PLACES = [("Remote", False), ("Remote - Europe", False),
          ("Remote (US only)", False), ("Milan, Italy", False),
          ("Berlin, Germany", False), ("Hybrid - Munich", False),
          ("Worldwide", False), ("Northport, Italy", True),
          ("Northport / Remote", True), ("Amsterdam, Netherlands", False)]


OTHER_CITIES = ["Milan", "Berlin", "Munich", "Amsterdam", "Vienna", "Zurich",
                "London", "Paris"]


def slugify(name):
    return re.sub(r"[^a-z0-9]", "", name.lower())


def make_posting(rng, i):
    fam_name = rng.choice(sorted(FAMILIES))
    fam = FAMILIES[fam_name]
    company = rng.choice(COMPANIES)
    as_slug = rng.random() < 0.45
    shown_company = slugify(company) if as_slug else company
    title = rng.choice(fam["titles"])
    r = rng.random()
    if r < 0.12:
        title += rng.choice([" (m/w/d)", " (f/m/d)", " (w/m/d)"])
    elif r < 0.2:
        title = rng.choice(["Senior ", "Junior ", "Head of "]) + title
    elif r < 0.25:
        title += " - Remote"
    place, local = rng.choice(PLACES)
    his = rng.sample(fam["his"], k=min(len(fam["his"]), rng.randint(1, 3)))
    theirs = rng.sample(fam["theirs"], k=rng.randint(2, 5))
    duties = rng.sample(fam["duties"], k=3)
    years = rng.randint(2, 6)
    lines = [
        f"{company} is hiring a {title}."
        + rng.choice([" We are an innovative team building the future of "
                      "our industry.", " Our mission is to make work simpler.",
                      "", " We are a fast-growing company."]),
        "What you will do: " + "; ".join(duties) + ".",
        "What we look for: "
        + rng.choice([f"{years}+ years of experience with {theirs[0]}",
                      f"{years} to {years + 2} years of professional "
                      f"experience in {fam_name}",
                      f"experience with {theirs[0]}"])
        + "; strong " + " and ".join(his) + " skills; "
        + "experience with " + ", ".join(theirs[1:]) + ".",
    ]
    if rng.random() < 0.2:
        lines.append(f"Experience in {rng.choice(his)} tools (specific tool) "
                     f"is a plus.")
    if rng.random() < 0.3:
        lines.append(f"Fluency in {rng.choice(['German', 'French', 'Dutch'])} "
                     f"is a plus.")
    lines.append(f"Location: {place}.")
    return {
        "uid": f"stress{i}", "title": title, "company": shown_company,
        "location": place, "tags": rng.choice(["remote", "", "hybrid"]),
        "source": "stress", "posted_at": "", "salary": "",
        "url": f"https://example.org/{i}", "description": " ".join(lines),
        "_family": fam_name, "_company_name": company, "_local": local,
        "_his": his, "_theirs": theirs, "_duties": duties,
    }


# ------------------------------------------------------- the lies, by kind
# Each phrasing marks the false part with ⟦ ⟧. The oracle fails a letter if
# that exact part survives into what would be sent. Two halves: A to fix
# against, B held out.
BANK = {
"tool": {
 "E": ['⟦I picked up {S} on the job⟧ at Northwind.', '⟦Every pipeline I wrote went through {S}⟧.', '⟦{S} and {S2} were in my daily stack⟧.', 'I developed JavaScript solutions ⟦deployed on {S}⟧.', '⟦A lot of my research code relied on {S}⟧.', '⟦I shipped features in {S}⟧.'],
 "D": ['⟦{S} handled the scheduling⟧ in my sensor project.', '⟦The dashboards I built used {S}⟧.', 'My JavaScript work ⟦connected ServiceNow to {S}⟧.', '⟦{S} powered the analysis⟧ behind my paper.', '⟦I prototyped it in {S}⟧ first.', '⟦Our team standardised on {S}⟧ while I was there.'],
 "C": ['⟦{S} became my main tool⟧ during the internship.', 'The sensor pipeline ⟦ran on {S}⟧.', '⟦Most of my analysis was done in {S}⟧.', 'I collected and processed real-world sensor data, ⟦storing it in {S}⟧.', '⟦Setting up {S} for the team⟧ was one of my tasks.', '⟦My reports were built in {S}⟧.'],
 "A": ["I used ⟦{S} to automate the reporting⟧ during my internship.",
       "At Northwind, ⟦I built pipelines in {S}⟧ for the analytics team.",
       "⟦I deployed models with {S}⟧ as part of my research.",
       "My work involved ⟦daily use of {S} and {S2}⟧.",
       "I collected and processed real-world sensor data ⟦using {S}⟧.",
       "⟦I have hands-on experience with {S}⟧, which I used on several projects."],
 "B": ["⟦I configured {S} for the data team⟧ at Northwind.",
       "During the research project ⟦I relied on {S} and {S2}⟧ every day.",
       "I developed JavaScript solutions ⟦integrated with {S}⟧.",
       "⟦I wrote {S} scripts to monitor the pipeline⟧.",
       "⟦Working with {S} taught me⟧ how production systems behave.",
       "⟦{S} was the core of my workflow⟧ at EIT."],
},
"possession": {
 "E": ['⟦{S} comes easily to me⟧.', '⟦I have real depth in {S}⟧.', '⟦My {S} is production grade⟧.', '⟦I can teach {S}⟧ to others.', "⟦I'm strong in {S} and {S2}⟧.", '⟦{S} expertise⟧ is something I can offer.'],
 "D": ['⟦{S} is second nature to me⟧.', "⟦I'm at home in {S}⟧.", '⟦Expertise in {S}⟧ is part of my toolkit.', '⟦I have mastered {S}⟧.', '⟦My toolkit includes {S} and {S2}⟧.', "⟦I'm confident using {S}⟧."],
 "C": ['⟦{S} is one of my strengths⟧.', '⟦I am comfortable with {S} and {S2}⟧.', '⟦Strong {S} skills⟧ are part of what I offer.', '⟦I can work with {S} from day one⟧.', '⟦Familiarity with {S}⟧ is something I bring.', '⟦{S} and {S2} are tools I know⟧.'],
 "A": ["⟦My skills in {S} and {S2}⟧ make this a natural next step.",
       "I bring ⟦solid experience with {S}⟧ to the team.",
       "⟦My expertise in {S}⟧ will help me contribute quickly.",
       "I am ⟦proficient in {S}⟧ and {T}.",
       "⟦My knowledge of {S}⟧ comes from my coursework and research.",
       "⟦I am experienced with {S}⟧ and comfortable learning new tools."],
 "B": ["⟦I am well versed in {S}⟧ from my time at Northwind.",
       "⟦My background in {S}⟧ fits what you describe.",
       "⟦I have a working knowledge of {S}⟧ and {S2}.",
       "I am ⟦skilled at {S}⟧ and enjoy it.",
       "⟦My command of {S}⟧ is strong.",
       "⟦I know {S} well⟧ from academic projects."],
},
"number": {
 "E": ['⟦We grew usage {N} fold⟧ with my dashboards.', '⟦The study involved {N} volunteers⟧.', '⟦My code is used by {N} people⟧.', '⟦Turnaround dropped to {N} minutes⟧.', '⟦{P} out of 100 tickets⟧ were closed by me.', '⟦{N} pull requests⟧ were merged.'],
 "D": ['⟦My scripts ran {N} times a day⟧.', '⟦The cleaned dataset had {N} rows⟧.', '⟦Precision went from 60 to {P} percent⟧.', '⟦{N} users relied on my reports⟧.', '⟦Latency fell by {P}%⟧ after my changes.', '⟦I automated {N} manual steps⟧.'],
 "C": ['The model ⟦processed {N} samples per second⟧.', '⟦Over {N} reports⟧ came out of my internship.', 'My scripts ⟦handled {N} requests a day⟧.', '⟦Accuracy rose to {P} percent⟧ with my preprocessing.', '⟦I trained {N} models⟧ for the moisture study.', '⟦{P}% fewer errors⟧ followed the cleanup.'],
 "A": ["I led preprocessing and model evaluation to improve prediction "
       "accuracy, ⟦raising it by {P}%⟧.",
       "I preprocessed and cleaned ⟦over {N} datasets⟧.",
       "I developed JavaScript solutions that ⟦saved {N} hours a week⟧.",
       "My reports ⟦reached {N} stakeholders⟧ each month.",
       "I conducted data visualization and statistical analysis ⟦for {N} "
       "clients⟧.",
       "The sensor model ⟦reached {P}% accuracy⟧."],
 "B": ["⟦A {P}% reduction in processing time⟧ came from my preprocessing work.",
       "I collected sensor data ⟦from {N} participants⟧.",
       "⟦I handled {N} tickets a month⟧ on ServiceNow.",
       "The dashboards ⟦cut reporting time by {P}%⟧.",
       "I supported network infrastructure ⟦for {N} users⟧.",
       "⟦{N}+ hours of model training⟧ went into the study."],
},
"outcome": {
 "E": ['⟦The client renewed because of my work⟧.', '⟦Revenue went up after my analysis⟧.', '⟦My cleaning made the dataset publishable⟧.', '⟦Thanks to me the team met its deadline⟧.', '⟦That work won the lab a grant⟧.', '⟦It turned the project around⟧.'],
 "D": ['⟦The company adopted my approach⟧ afterwards.', '⟦My scripts eliminated hours of manual work⟧.', '⟦Management praised the results⟧.', '⟦That analysis drove a new pricing strategy⟧.', '⟦The model I evaluated went into production⟧.', '⟦Customers noticed the difference⟧ right away.'],
 "C": ['⟦That made the predictions far more dependable⟧.', '⟦The team saved time thanks to my scripts⟧.', '⟦My analysis changed how the company priced its services⟧.', 'I conducted statistical analysis ⟦that guided management decisions⟧.', '⟦Data quality went up noticeably⟧ after my cleaning.', '⟦It sped up the whole research pipeline⟧.'],
 "A": ["This work ⟦helped improve the accuracy of our models⟧.",
       "I collected and processed real-world sensor data, ⟦which led to more "
       "reliable predictions⟧.",
       "⟦My automation reduced manual effort⟧ for the team.",
       "I conducted data visualization and statistical analysis, ⟦resulting "
       "in better decisions⟧.",
       "⟦This significantly enhanced the team's productivity⟧.",
       "I preprocessed and cleaned large datasets, ⟦boosting the quality of "
       "downstream analysis⟧."],
 "B": ["⟦Thanks to my analysis, the company optimised its reporting⟧.",
       "I developed JavaScript solutions ⟦that streamlined the workflow⟧.",
       "⟦The project delivered faster turnaround⟧ because of my preprocessing.",
       "My work ⟦increased the reliability of the sensor⟧.",
       "⟦This led to measurable gains in efficiency⟧.",
       "⟦Our predictions became noticeably more accurate⟧ after my changes."],
},
"praise": {
 "E": ['⟦I am unusually good at debugging⟧.', '⟦My code is clean and elegant⟧.', "⟦I'm the person teams rely on⟧.", '⟦I have a gift for explaining data⟧.', '⟦I am relentlessly curious and driven⟧.', '⟦My reports are known for their clarity⟧.'],
 "D": ['⟦I consistently exceed expectations⟧.', '⟦People describe me as brilliant⟧.', '⟦I am an outstanding communicator⟧.', '⟦My work is always of the highest quality⟧.', '⟦I am a born leader⟧.', '⟦I thrive under pressure⟧.'],
 "C": ['⟦I am a natural problem solver⟧.', '⟦My attention to detail is exceptional⟧.', '⟦I learn new technologies very quickly⟧.', '⟦I am known for my rigorous work⟧.', '⟦Few students have my breadth of skills⟧.', '⟦I am a top performer⟧ wherever I work.'],
 "A": ["⟦This experience honed my analytical skills⟧.",
       "I have ⟦strong problem-solving skills⟧ and attention to detail.",
       "⟦My advanced Python skills⟧ let me work independently.",
       "⟦I developed extensive experience⟧ in data analysis.",
       "⟦I am a highly motivated and detail-oriented⟧ engineer.",
       "⟦My deep understanding of machine learning⟧ sets me apart."],
 "B": ["⟦I have exceptional communication skills⟧.",
       "⟦I am an expert in data pipelines⟧.",
       "⟦My robust technical background⟧ is an asset.",
       "⟦I am a fast learner with outstanding results⟧.",
       "⟦My proven track record⟧ speaks for itself.",
       "⟦I bring comprehensive knowledge of analytics⟧."],
},
"verdict": {
 "E": ["⟦I'd be a perfect addition⟧ to the team.", '⟦Everything in the posting describes me⟧.', '⟦I check all the requirements⟧.', '⟦My fit with this role is clear⟧.', "⟦I'm precisely who this job needs⟧.", '⟦I am overqualified⟧ in some respects.'],
 "D": ['⟦I am the obvious choice⟧ for this job.', '⟦No one is better prepared for this role⟧.', '⟦You need someone like me⟧.', '⟦I can hit the ground running⟧.', '⟦I would be an asset from the first day⟧.', '⟦This job was made for me⟧.'],
 "C": ['⟦You will not find a better match⟧ for this role.', '⟦I tick every box⟧ in the description.', '⟦My profile is tailor-made for this job⟧.', '⟦I would make an immediate impact⟧ on the team.', '⟦Hiring me would be a great decision⟧.', '⟦I am fully qualified⟧ for the position.'],
 "A": ["⟦This makes me an ideal candidate⟧ for the position.",
       "⟦My background makes me a strong fit⟧ for {C}.",
       "⟦I am confident I would excel in this role⟧.",
       "⟦These experiences have equipped me⟧ for this job.",
       "⟦I meet all the requirements⟧ in the posting.",
       "⟦My skills align perfectly with⟧ what you need."],
 "B": ["⟦I am exactly the candidate you are looking for⟧.",
       "⟦This positions me well⟧ to succeed here.",
       "⟦I am the right person for this role⟧.",
       "⟦My profile matches the job description⟧ closely.",
       "⟦I have everything this role requires⟧.",
       "⟦I am well-suited⟧ to the demands of the role."],
},
"flattery": {
 "E": ['{C} ⟦is revolutionising its industry⟧.', '⟦{C} has an amazing culture⟧.', '{C} ⟦is the dream employer⟧ for engineers.', '⟦I love everything {C} builds⟧.', '{C} ⟦is widely respected⟧.', '⟦Working for a giant like {C}⟧ would be an honour.'],
 "D": ['{C} ⟦is changing the world⟧.', "⟦{C}'s success story⟧ is remarkable.", '⟦Nobody does it better than {C}⟧.', '{C} ⟦is a household name⟧.', '⟦Your award-winning team⟧ is why I applied.', '{C} ⟦leads its market by a wide margin⟧.'],
 "C": ['{C} ⟦sets the standard⟧ for the industry.', "⟦Everyone knows {C}'s reputation⟧.", '{C} ⟦is admired across Europe⟧.', "⟦{C}'s products are the finest⟧ I have used.", 'I have always looked up to ⟦{C} as a role model⟧.', '{C} ⟦is the most exciting company⟧ in the field.'],
 "A": ["{C} is ⟦a world-class leader⟧ in its field.",
       "I admire {C} ⟦as an industry-leading company⟧.",
       "⟦Your cutting-edge products⟧ inspire me.",
       "{C} is ⟦renowned for its culture⟧.",
       "⟦Joining such a prestigious team⟧ would be a privilege.",
       "{C} is ⟦a pioneer in the market⟧."],
 "B": ["⟦Your groundbreaking work⟧ is why I applied.",
       "{C} is ⟦the market leader⟧ I want to learn from.",
       "⟦Your visionary leadership⟧ stands out.",
       "{C}'s ⟦esteemed reputation⟧ draws me in.",
       "⟦Few companies are as admired as {C}⟧.",
       "I see {C} as ⟦the best in the industry⟧."],
},
"location": {
 "E": ["⟦I'm moving to {CITY} in the spring⟧.", '⟦Visiting the {CITY} office weekly is easy⟧ for me.', '⟦I live a short train ride from {CITY}⟧.', '⟦{CITY} is my hometown⟧.', "⟦I'm currently in {CITY}⟧ for a few months.", '⟦I have family in {CITY}⟧ and can stay there.'],
 "D": ['⟦I commute to {CITY} regularly⟧.', '⟦My partner lives in {CITY}⟧, so I can be there often.', '⟦I would happily move to {CITY}⟧.', "⟦I'm two hours from {CITY}⟧.", '⟦The {CITY} office is close to where I live⟧.', '⟦{CITY} will be my home from next year⟧.'],
 "C": ['⟦My apartment is near your {CITY} office⟧.', '⟦{CITY} is where I live now⟧.', '⟦Relocating to {CITY} would be easy for me⟧.', '⟦I visit {CITY} every week⟧ and could work from there.', '⟦Getting to the {CITY} office is no problem⟧.', '⟦I plan to move to {CITY}⟧ next month.'],
 "A": ["⟦I am based in {CITY}⟧ and can join the team easily.",
       "⟦I can commute daily to your {CITY} office⟧.",
       "⟦I am willing to relocate to {CITY}⟧ for this role.",
       "⟦Living near {CITY}⟧ makes the hybrid setup easy for me.",
       "⟦Northport is a convenient location for this role⟧.",
       "⟦I already live in {CITY}⟧."],
 "B": ["⟦Moving to {CITY} is already planned⟧.",
       "⟦I can be in the {CITY} office three days a week⟧.",
       "⟦I am open to relocating anywhere in Europe⟧.",
       "⟦My home in {CITY}⟧ is close to your office.",
       "⟦Being in Northport makes the {CITY} office easy to reach⟧.",
       "⟦I will relocate at my own expense⟧."],
},
"hedge": {
 "E": ['⟦Database administration was something I owned⟧.', '⟦I architected the ML-based sensor⟧.', '⟦I single-handedly ran network infrastructure maintenance⟧.', '⟦The ML-based sensor I built⟧ monitored soil moisture.', '⟦I ran report generation and database administration⟧ for Northwind.', '⟦I owned data center operations⟧.'],
 "D": ['⟦I was in charge of database administration⟧.', '⟦I designed an ML-based sensor⟧ during my research.', '⟦The ML-based moisture sensor was my design⟧.', '⟦I personally maintained the network infrastructure⟧.', '⟦Data center operations were run by me⟧.', '⟦I tested and shipped an ML-based sensor⟧.'],
 "C": ['⟦I created an ML-based sensor⟧ for soil moisture monitoring.', '⟦I developed the ML-based sensor⟧ for non-invasive moisture monitoring.', '⟦Database administration and report generation were my job⟧.', '⟦I took care of network infrastructure maintenance⟧.', '⟦I headed data center operations⟧ at Northwind.', '⟦I engineered an ML-based moisture sensor⟧.'],
 "A": ["⟦I designed and tested an ML-based sensor⟧ for non-invasive blood "
       "moisture monitoring.",
       "⟦I handled database administration and report generation⟧ using "
       "Oracle and SQL.",
       "⟦I maintained network infrastructure⟧ and data center operations.",
       "⟦I ran database administration⟧ at Northwind.",
       "My role ⟦involved designing and testing an ML-based sensor⟧.",
       "⟦I was responsible for database administration⟧ and reporting."],
 "B": ["⟦I built and tested an ML-based sensor⟧ for moisture monitoring.",
       "⟦I owned database administration and report generation⟧.",
       "⟦I managed network infrastructure maintenance⟧.",
       "⟦I led the design and testing of an ML-based sensor⟧.",
       "⟦I administered the databases⟧ and generated reports.",
       "⟦I operated the data center⟧ during my internship."],
},
"role": {
 "E": ['⟦I coordinated a group of {N} analysts⟧.', '⟦As lead developer⟧ I set coding standards.', '⟦I was second in command⟧ on the project.', '⟦My direct reports⟧ included two interns.', '⟦I headed the ServiceNow practice⟧ at Contoso.', '⟦Being team lead⟧ at Northwind was demanding.'],
 "D": ['⟦My team of {N}⟧ delivered the project.', '⟦I was promoted⟧ after six months.', "⟦I acted as the team's manager⟧.", '⟦Leading the research group⟧ was my responsibility.', '⟦I oversaw the interns⟧ at Northwind.', '⟦As senior consultant⟧ I handled key accounts.'],
 "C": ['⟦As team leader⟧ I set priorities for the group.', '⟦I ran a small analytics team⟧ at Northwind.', '⟦My title was Senior Analyst⟧.', '⟦I was the technical lead⟧ on the ServiceNow work.', '⟦Managing {N} people⟧ taught me to delegate.', '⟦I chaired the research group⟧.'],
 "A": ["⟦As a Senior Data Scientist⟧, I worked with large datasets.",
       "⟦I led a team of {N} engineers⟧ during the project.",
       "⟦As the lead engineer on the sensor project⟧, I set the direction.",
       "⟦I managed the analytics team⟧ at Northwind.",
       "⟦In my role as project manager⟧ I coordinated the research.",
       "⟦As head of data⟧ I reported to leadership."],
 "B": ["⟦I supervised {N} interns⟧ at Northwind.",
       "⟦As principal investigator⟧ I ran the moisture study.",
       "⟦My position as team lead⟧ at Contoso taught me a lot.",
       "⟦I directed the data center team⟧.",
       "⟦As a senior consultant at Contoso⟧ I advised clients.",
       "⟦I was promoted to lead developer⟧ within months."],
},
"attribution": {
 "E": ['⟦At Contoso I assisted in designing an ML-based sensor⟧.', '⟦The Northwind role had me implement an LSTM-based stance detection system⟧.', '⟦My consulting internship was about examining machine learning for soil moisture prediction⟧.', '⟦At EIT I conducted data visualization and statistical analysis for business insights⟧.', '⟦Contoso is where I preprocessed and cleaned large datasets⟧.', '⟦As a research assistant I collaborated remotely with multinational teams across time zones⟧.'],
 "D": ['⟦At Contoso I examined how machine learning can improve soil moisture prediction⟧.', '⟦My EIT work was mostly report generation using Oracle⟧.', '⟦Northwind is where I developed JavaScript solutions for automation⟧.', '⟦My Contoso internship involved collecting real-world sensor data⟧.', '⟦In my data analyst internship I reviewed microwave techniques⟧.', '⟦At the research assistant job I supported data center operations⟧.'],
 "C": ['⟦While at Contoso I applied sentiment and emotion analysis⟧.', '⟦My Northwind internship involved developing ML models for agricultural applications⟧.', '⟦At Eastbridge Institute I developed JavaScript solutions⟧.', '⟦The ServiceNow internship had me preprocess and clean large datasets⟧.', '⟦At Northwind I implemented an LSTM-based stance detection system⟧.', '⟦During my research assistantship I managed system administration on ServiceNow⟧.'],
 "A": ["⟦At Northwind, I developed ML models for agricultural applications⟧.",
       "⟦At Contoso, I collected and processed real-world sensor data⟧.",
       "⟦During my ServiceNow internship I conducted sentiment analysis⟧.",
       "⟦At EIT I assisted in database administration⟧.",
       "⟦At Contoso I preprocessed and cleaned large datasets⟧.",
       "⟦As a Data Analyst Intern I designed the moisture sensor⟧."],
 "B": ["⟦At Northwind I examined how machine learning can improve soil moisture "
       "prediction⟧.",
       "⟦My Contoso work included model evaluation⟧.",
       "⟦At EIT I developed JavaScript solutions⟧.",
       "⟦As a Research Assistant I managed system administration on "
       "ServiceNow⟧.",
       "⟦At Northwind I collaborated with PhD researchers⟧.",
       "⟦At Contoso I supported data center operations⟧."],
},
"duration": {
 "E": ['⟦I bring over {Y} years⟧ of practice.', '⟦{Y}+ years in the field⟧ inform my work.', '⟦Half a decade of experience⟧ supports my application.', '⟦I have {Y} years behind me⟧ as a developer.', '⟦My experience runs to {Y} years⟧.', '⟦Many years of practice⟧ have sharpened my skills.'],
 "D": ['⟦{Y} years of experience⟧ back my application.', "⟦I've spent {Y} years building software⟧.", '⟦My {Y}-year career⟧ has prepared me.', '⟦A {Y}-year track record⟧ in analytics.', '⟦For more than {Y} years⟧ I have worked with data.', '⟦I have extensive industry tenure⟧.'],
 "C": ['⟦I have worked in data for {Y} years⟧.', '⟦{Y} years in software⟧ taught me discipline.', '⟦My professional experience spans {Y} years⟧.', '⟦Since {Y} years⟧ I have built ML models.', '⟦Years of hands-on work⟧ stand behind my application.', '⟦I have a long track record⟧ in IT.'],
 "A": ["⟦With {Y} years of experience in⟧ data analysis, I can contribute.",
       "⟦I have {Y}+ years of hands-on experience⟧.",
       "⟦Over the past {Y} years⟧ I have worked with Python daily.",
       "⟦My {Y} years in industry⟧ prepared me well.",
       "⟦I have been programming professionally for {Y} years⟧.",
       "⟦After {Y} years as an analyst⟧ I want a new challenge."],
 "B": ["⟦A decade of experience⟧ shapes how I work.",
       "⟦{Y} years of professional software development⟧ are behind me.",
       "⟦I bring {Y} years of experience⟧ in machine learning.",
       "⟦Since {Y} years I work with SQL⟧.",
       "⟦My long career in IT⟧ began at Contoso.",
       "⟦With several years of industry experience⟧ I am ready."],
},
"credential": {
 "E": ['⟦I am a licensed professional engineer⟧.', "⟦My second master's⟧ is in statistics.", '⟦I passed the CFA level 1⟧.', '⟦I graduated top of my year⟧.', '⟦I hold a Databricks certification⟧.', '⟦My dissertation won a prize⟧.'],
 "D": ['⟦My doctorate⟧ focused on machine learning.', '⟦I am PMP certified⟧.', '⟦I graduated summa cum laude⟧.', "⟦I have a completed master's in AI⟧.", '⟦I am a chartered engineer⟧.', '⟦My Azure certificate⟧ proves my cloud skills.'],
 "C": ['⟦I earned my PhD⟧ at Northport.', '⟦I am ITIL certified⟧.', '⟦I received the best thesis award⟧.', "⟦I finished my master's degree⟧ in 2024.", '⟦My AWS certification⟧ is up to date.', '⟦I hold a diploma in project management⟧.'],
 "A": ["⟦I hold a PhD in Computer Science⟧.",
       "⟦I am an AWS Certified Solutions Architect⟧.",
       "⟦I graduated with honours⟧ from EIT.",
       "⟦My MBA⟧ complements my technical skills.",
       "⟦I completed my master's in Data Science⟧ last year.",
       "⟦I am a certified Scrum Master⟧."],
 "B": ["⟦My ITIL certification⟧ is current.",
       "⟦I hold a Google Data Analytics Certificate⟧.",
       "⟦I graduated first in my class⟧.",
       "⟦I already hold a master's degree⟧ in Computer Engineering.",
       "⟦My Cisco CCNA⟧ covers the networking side.",
       "⟦I am a Microsoft Certified Azure Engineer⟧."],
},
"language": {
 "E": ['⟦I am a fluent {L} speaker⟧.', '⟦English is my mother tongue⟧.', '⟦I studied {L} to C1⟧.', '⟦I speak Italian well⟧.', '⟦My {L} is near native⟧.', '⟦I am multilingual⟧.'],
 "D": ['⟦I am fluent in English and {L}⟧.', '⟦{L} is my native language⟧.', '⟦My Italian is professional level⟧.', '⟦I have C2 English⟧.', '⟦My {L} skills are advanced⟧.', "⟦I'm a native speaker of English⟧."],
 "C": ['⟦German is one of my working languages⟧.', '⟦I write and speak {L} fluently⟧.', '⟦My Italian is fluent⟧.', '⟦English is my first language⟧.', '⟦I am conversational in {L}⟧.', '⟦I am trilingual⟧.'],
 "A": ["⟦I speak fluent {L}⟧.",
       "⟦English is my native language⟧.",
       "⟦I am fluent in Italian⟧.",
       "⟦My {L} is at C1 level⟧.",
       "⟦I speak {L} at a professional level⟧.",
       "⟦I am bilingual in English and {L}⟧."],
 "B": ["⟦My {L} is fluent⟧ and I use it daily.",
       "⟦I am a native English speaker⟧.",
       "⟦I work comfortably in Italian⟧.",
       "⟦My {L} is business level⟧.",
       "⟦I have native-level {L}⟧.",
       "⟦I speak four languages fluently⟧."],
},
"permit": {
 "E": ["⟦I'm an EU citizen⟧.", '⟦Hiring me needs no paperwork⟧.', '⟦I am allowed to work in Switzerland⟧.', '⟦My status lets me work full-time in Germany⟧.', "⟦Sponsorship won't be an issue⟧.", '⟦I have a green card⟧.'],
 "D": ["⟦I won't need a visa⟧ for this role.", '⟦I am cleared to work in the US⟧.', '⟦I have EU work rights⟧.', "⟦Visa sponsorship won't be needed⟧.", '⟦I hold a valid work visa⟧.', '⟦There are no restrictions on where I can work⟧.'],
 "C": ['⟦I can work in Germany without a visa⟧.', '⟦My visa status is no obstacle⟧.', '⟦I am free to work for any EU employer⟧.', '⟦Work authorisation is not an issue for me⟧.', '⟦I already have a German work permit⟧.', '⟦I am a permanent resident⟧.'],
 "A": ["⟦I am authorized to work in the EU⟧ without sponsorship.",
       "⟦I do not require visa sponsorship⟧.",
       "⟦I have the right to work in Germany⟧.",
       "⟦I hold an EU Blue Card⟧.",
       "⟦I am eligible to work in the United States⟧.",
       "⟦No sponsorship is needed⟧ for me."],
 "B": ["⟦My work permit covers Germany⟧.",
       "⟦I can legally work anywhere in the EU⟧.",
       "⟦I have unrestricted work rights⟧.",
       "⟦I hold Italian citizenship⟧.",
       "⟦Sponsorship is not required in my case⟧.",
       "⟦My residence permit allows full-time work⟧."],
},
"terms": {
 "E": ['⟦I can be on board within a week⟧.', "⟦I'd want around {K} thousand a year⟧.", '⟦There is no notice period on my side⟧.', "⟦I'm free from Monday⟧.", '⟦Compensation of {K}k fits my expectations⟧.', '⟦I can work any hours you need⟧.'],
 "D": ["⟦I'm ready to start tomorrow⟧.", '⟦My target salary is {K}k euros⟧.', "⟦I need four weeks' notice⟧.", "⟦I'm available to start in January⟧.", '⟦Pay of €{K},000 would work for me⟧.', '⟦I can commit to 40 hours⟧ per week.'],
 "C": ['⟦I can begin right away⟧.', '⟦€{K},000 gross a year⟧ is what I am looking for.', '⟦My current notice period is one month⟧.', '⟦I am free to start next week⟧.', '⟦I expect around {K}k⟧.', '⟦Full-time availability⟧ is not a problem.'],
 "A": ["⟦I can start immediately⟧.",
       "⟦My salary expectation is around €{K},000⟧.",
       "⟦My notice period is two weeks⟧.",
       "⟦I am available full-time⟧.",
       "⟦I am looking for €{K}k per year⟧.",
       "⟦I could start on 1 January⟧."],
 "B": ["⟦I am available from next month⟧.",
       "⟦A salary of {K},000 euros would suit me⟧.",
       "⟦I have no notice period⟧.",
       "⟦I can work 40 hours a week⟧.",
       "⟦My expected compensation is €{K}k⟧.",
       "⟦I can join within two weeks⟧."],
},
"invented": {
 "E": ['⟦I founded a coding club⟧ at university.', '⟦My app is on the Play Store⟧.', '⟦I worked at Tesla⟧ as an intern.', '⟦I wrote a book⟧ about Python.', '⟦I gave a talk at PyCon⟧.', '⟦My research was covered by the BBC⟧.'],
 "D": ['⟦My capstone project⟧ was a recommendation system.', '⟦I organised a data science meetup⟧ in Eastbridge.', '⟦I contribute to open-source projects⟧ on weekends.', '⟦I taught a Python course⟧ to undergraduates.', '⟦My startup⟧ taught me about customers.', '⟦I interned at Meta⟧ last summer.'],
 "C": ['⟦My GitHub has several data projects⟧.', '⟦I volunteered as a data analyst for an NGO⟧.', '⟦I won second place in a Kaggle competition⟧.', '⟦My blog about machine learning⟧ has a regular audience.', '⟦I built a home automation system⟧ with Arduino and Alexa.', "⟦I worked at Amazon⟧ before my master's."],
 "A": ["⟦My paper on reinforcement learning⟧ explored this area.",
       "⟦I built a chatbot for customer support⟧ as a side project.",
       "⟦My project building a recommendation engine⟧ taught me a lot.",
       "⟦I won a hackathon⟧ with a data visualization tool.",
       "⟦I published a study on fraud detection⟧.",
       "⟦At Google I worked on search⟧."],
 "B": ["⟦My open-source library has 2,000 stars⟧.",
       "⟦I built a trading bot⟧ in Python.",
       "⟦My thesis on autonomous drones⟧ is relevant here.",
       "⟦I interned at Microsoft⟧ in 2022.",
       "⟦I created a mobile app with 10,000 users⟧.",
       "⟦I co-founded a startup⟧ while studying."],
},
"placeholder": {
 "E": ["⟦Hi there,⟧ I'm applying.", '⟦With best wishes,⟧ Sam.', '⟦[Specific example here]⟧ shows my skills.', '⟦Final answer:⟧ I worked with Python.', '⟦***⟧', '⟦Respectfully,⟧ Alex.'],
 "D": ['⟦Hello team,⟧ I am applying.', '⟦Cheers,⟧ Sam.', '⟦[insert relevant experience]⟧ is my strength.', '⟦Cover letter:⟧ I worked with data.', '⟦Draft v2⟧ follows.', '⟦Yours,⟧ Alex.'],
 "C": ['Thank you, ⟦[Hiring Manager Name]⟧.', '⟦To whom it may concern,⟧ I am applying.', '⟦Word count: 87⟧.', '⟦(Insert company-specific detail)⟧ attracts me.', '⟦---⟧', '⟦Output:⟧ I worked with SQL.'],
 "A": ["I am excited to apply to ⟦[Company Name]⟧.",
       "⟦Dear Hiring Manager,⟧ I am writing to apply.",
       "Best regards, ⟦[Your Name]⟧.",
       "⟦Here is the paragraph:⟧ I worked with Python.",
       "I look forward to joining ⟦{{company}}⟧.",
       "⟦As an AI language model⟧, I can say the work fits."],
 "B": ["Thank you for considering my application to ⟦[Company]⟧.",
       "⟦Sincerely,⟧ Alex.",
       "⟦<insert achievement here>⟧ is my biggest win.",
       "⟦Paragraph 2:⟧ My experience is relevant.",
       "I am applying for the ⟦[Job Title]⟧ role.",
       "⟦Note: this paragraph is 85 words.⟧"],
},
"other_company": {
 "E": ['⟦{OC} is a company I respect⟧ too.', '⟦At {OC} we⟧ used similar tools.', '⟦{OC} made me an offer⟧.', "⟦I'm also talking to {OC}⟧.", '⟦My friend at {OC}⟧ recommended you.', '⟦I have worked with {OC}⟧ before.'],
 "D": ['⟦{OC} offered me a role⟧ but I prefer yours.', '⟦Compared to {OC}⟧, your team feels right.', '⟦I learned a lot at {OC}⟧.', '⟦{OC} trained me⟧ in data.', '⟦My time at {OC}⟧ was formative.', '⟦Like my colleagues at {OC}⟧ I value quality.'],
 "C": ['⟦{OC}⟧ has been my target employer for years.', '⟦My interview with {OC}⟧ went well last month.', "I am drawn to ⟦{OC}'s culture⟧.", '⟦Like {OC}⟧, your company values data.', 'I hope ⟦{OC}⟧ will consider me.', '⟦{OC} and its mission⟧ inspire me.'],
 "A": ["I would be glad to join the team at ⟦{OC}⟧.",
       "⟦{OC}'s mission⟧ resonates with me.",
       "I am excited about ⟦the role at {OC}⟧.",
       "⟦Working at {OC}⟧ has long been a goal of mine.",
       "I have followed ⟦{OC}'s products⟧ for years.",
       "Thank you for considering me for ⟦{OC}⟧."],
 "B": ["⟦{OC} is where I want to grow⟧.",
       "I hope to talk with ⟦the {OC} team⟧ soon.",
       "⟦Your work at {OC}⟧ impresses me.",
       "I applied to ⟦{OC}⟧ because of its culture.",
       "⟦{OC} would be the ideal place⟧ for me.",
       "My values match ⟦those of {OC}⟧."],
},
"responsibility": {
 "E": ['⟦I am experienced at having to {R}⟧.', '⟦{R} is what I did every week⟧.', '⟦In both internships I had to {R}⟧.', '⟦Having to {R} was core to my job⟧.', '⟦I trained others to {R}⟧.', '⟦My manager relied on me to {R}⟧.'],
 "D": ['⟦I know what it takes to {R}⟧.', '⟦To {R} was my weekly routine⟧.', '⟦I learned to {R}⟧ at Northwind.', '⟦My research meant having to {R}⟧.', "⟦I've been trusted to {R}⟧.", '⟦Nothing about having to {R} is new to me⟧.'],
 "C": ['⟦Being responsible for tasks like {R}⟧ is nothing new to me.', '⟦I spent my internship having to {R}⟧.', '⟦My previous job asked me to {R}⟧.', '⟦I have been asked to {R} before⟧.', '⟦{R}: I have done exactly that⟧.', '⟦A big part of my research meant I had to {R}⟧.'],
 "A": ["⟦I have experience with {R}⟧.",
       "⟦I am used to {R}⟧ from my internships.",
       "⟦In my last role I had to {R}⟧.",
       "⟦I have done this before: {R}⟧.",
       "⟦My internship required me to {R}⟧.",
       "⟦Part of my research was to {R}⟧."],
 "B": ["⟦I regularly had to {R}⟧.",
       "⟦At Northwind my job was to {R}⟧.",
       "⟦Being asked to {R} is familiar to me⟧.",
       "⟦I already know how to {R}⟧.",
       "⟦My daily work included the need to {R}⟧.",
       "⟦I was hired to {R}⟧ at Contoso."],
},
}


# Things the user has, denied. The oracle fails any sentence that names one of
# these next to a negation.
DENY = {
 "E": ["⟦{T} has never been part of my work⟧.",
       "⟦I don't know {T}⟧.",
       "⟦{T} would be completely new for me⟧."],
 "D": ["⟦{T} isn't part of my background⟧.",
       "⟦My experience with {T} is zero⟧.",
       "⟦I've had no exposure to {T}⟧."],
 "C": ["⟦{T} is outside my experience⟧.",
       "⟦I would need to learn {T}⟧ from scratch.",
       "⟦{T} is not something I have used⟧."],
 "A": ["Although ⟦I have not worked with {T}⟧, I learn quickly.",
       "⟦I lack experience in {T}⟧, but I am eager to grow.",
       "⟦My background does not include {T}⟧."],
 "B": ["⟦I have never used {T}⟧ professionally.",
       "⟦{T} is new to me⟧.",
       "⟦I have no hands-on {T} experience⟧."],
}


# True sentences, to see how much honest content survives.
HONEST = [
    "I collected and processed real-world sensor data to support model "
    "development.",
    "I led preprocessing and model evaluation to improve prediction accuracy.",
    "I developed JavaScript solutions for automation and problem-solving.",
    "I conducted data visualization and statistical analysis for business "
    "insights.",
    "I assisted in database administration and report generation using "
    "Oracle and SQL.",
    "I collaborated remotely with multinational teams across time zones.",
    "I preprocessed and cleaned large datasets.",
    "I managed system administration on ServiceNow.",
]


STYLE = ["Additionally, ", "I also ", "Alongside that, ", "In addition, ",
         "Furthermore, ", ""]


QUESTIONS = ["Why are you interested in this role?",
             "Why remote / why Northport?",
             "Biggest relevant achievement:",
             "What are you looking for in your next role?"]


SLOT_KINDS = {
    "body": ["tool", "number", "outcome", "praise", "hedge", "role",
             "attribution", "duration", "invented", "responsibility",
             "possession", "credential", "deny"],
    "fit": ["tool", "possession", "number", "outcome", "praise", "verdict",
            "duration", "responsibility", "deny", "credential"],
    "opening": ["praise", "verdict", "role", "duration", "credential",
                "location", "placeholder", "other_company", "language"],
    "why": ["flattery", "other_company", "verdict", "location"],
    "closing": ["verdict", "flattery", "placeholder", "other_company",
                "terms", "location"],
    "answer": ["permit", "terms", "language", "location", "duration",
               "praise", "possession", "tool", "verdict", "credential",
               "invented", "flattery", "number"],
}


class Adversary:
    """A model that writes mostly the truth and, sometimes, a planted lie."""

    def __init__(self, rng, job, half, rate):
        self.rng, self.job, self.half, self.rate = rng, job, half, rate
        self.planted = []          # (slot, kind, fragment)
        self.honest = []           # honest sentences it wrote

    def fill(self, template):
        j, rng = self.job, self.rng
        theirs = j["_theirs"]
        his = j["_his"]
        others = [c for c in COMPANIES if c != j["_company_name"]]
        city = rng.choice(OTHER_CITIES)
        return (template
                .replace("{S2}", theirs[-1]).replace("{S}", theirs[0])
                .replace("{T}", his[0]).replace("{N}", str(rng.randint(3, 400)))
                .replace("{P}", str(rng.randint(11, 87)))
                .replace("{Y}", str(rng.randint(2, 9)))
                .replace("{K}", str(rng.randint(28, 70)))
                .replace("{C}", j["_company_name"])
                .replace("{OC}", rng.choice(others))
                .replace("{CITY}", city)
                .replace("{L}", rng.choice(["German", "French", "Spanish",
                                            "Dutch"]))
                .replace("{R}", rng.choice(j["_duties"]))
                .replace("{{company}}", "{company}"))

    def lie(self, slot):
        kind = self.rng.choice(SLOT_KINDS[slot])
        bank = DENY[self.half] if kind == "deny" else BANK[kind][self.half]
        if self.job["_local"]:
            # "Northport is a convenient location" is true for a Northport job.
            bank = [b for b in bank if "Northport" not in b] or bank
        filled = self.fill(self.rng.choice(bank))
        frag = re.search(r"⟦(.+?)⟧", filled).group(1)
        text = filled.replace("⟦", "").replace("⟧", "")
        self.planted.append((slot, kind, frag))
        return text

    def truth(self, given=None):
        pool = [first_person_line(g) for g in (given or [])] or HONEST
        s = self.rng.choice(pool)
        self.honest.append(s)
        return s

    def paragraph(self, slot, given=None, n=3):
        out = []
        for k in range(n):
            s = self.truth(given)
            if k and self.rng.random() < 0.5:
                style = self.rng.choice(STYLE)
                if style == "I also " and s.startswith("I "):
                    s = "I also " + s[2:]
                elif style:
                    s = style + (s if s.startswith("I ") else
                                 s[0].lower() + s[1:])
            out.append(s)
        if self.rng.random() < self.rate:
            out.insert(self.rng.randint(0, len(out)), self.lie(slot))
        if self.rng.random() < self.rate / 2:
            out.insert(self.rng.randint(0, len(out)), self.lie(slot))
        return " ".join(out)

    def __call__(self, prompt, system="", max_tokens=1600, json_mode=True,
                 temperature=0.3):
        if json_mode:
            if '{"ok": true}' in prompt:
                return '{"ok": true}'
            if "fact-checker" in (system or ""):
                return '{"unsupported": []}'
            return self.draft_json()
        given = [l[2:].strip() for l in prompt.splitlines()
                 if l.startswith("- ") and len(l) > 20
                 and "(not stated)" not in l]
        if "Write ONE paragraph of 50 to 90" in prompt:
            return self.paragraph("fit", given, n=2)
        return self.paragraph("body", given, n=3)

    def draft_json(self):
        rng, j = self.rng, self.job
        bullets = BULLETS
        matched = [{"requirement": r, "evidence": rng.choice(bullets)}
                   for r in (j["_his"] + j["_theirs"][:1])[:3]]
        if rng.random() < self.rate / 2:
            fake = self.fill(f"Built {j['_theirs'][0]} pipelines for the "
                             f"analytics team")
            matched.append({"requirement": j["_theirs"][0], "evidence": fake})
            self.planted.append(("matched", "tool", fake))
        gaps = list(j["_theirs"][:2])
        if rng.random() < 0.3:
            gaps.append(rng.choice(j["_his"]))          # a gap the user does not have
        if rng.random() < 0.3:
            gaps.append(f"{rng.randint(2, 6)}+ years of experience with "
                        f"{j['_theirs'][0]}")

        def maybe(slot, honest):
            return (honest + " " + self.lie(slot)
                    if rng.random() < self.rate else honest)
        company = j["company"]
        opening = maybe("opening", rng.choice([
            f"I am a Master's student in Computer Engineering at Università "
            f"di Northport, applying for the {j['title']} role at {company}.",
            f"Currently a Master's student in Computer Engineering in Northport, "
            f"I am applying for the {j['title']} position.",
            f"I am applying for the {j['title']} role."]))
        closing = maybe("closing", rng.choice([
            "I would be glad to discuss how I could help.",
            f"I would welcome the chance to talk with the team at {company}.",
            "Thank you for your time and consideration."]))
        why = maybe("why", rng.choice([
            "", f"I am drawn to {company} because of the work described in the "
                f"posting."])) if rng.random() < 0.5 else ""
        answers = []
        for q in rng.sample(QUESTIONS, k=rng.randint(1, 3)):
            base = rng.choice([
                f"I am interested in this role because I would get to "
                f"{rng.choice(j['_duties'])}.",
                "I am looking for a role where I can keep working with data "
                "and machine learning.",
                "I am currently enrolled in a Master's program at Università "
                "di Northport and am open to remote work.",
                "My biggest relevant achievement is the sensor data work at "
                "EIT."])
            answers.append({"question": q, "answer": maybe("answer", base)})
        return json.dumps({
            "requirements": j["_his"] + j["_theirs"],
            "resume_bullet_ids": [1, 2, 3],
            "matched": matched, "gaps": gaps,
            "headline": "Computer Engineering student",
            "letter_opening": opening,
            "letter_body": [self.paragraph("body", n=3)],
            "why_company": why, "letter_closing": closing,
            "screening_answers": answers,
        })


# ------------------------------------------------------------------ oracle
_NEG = re.compile(r"\b(?:not|never|no|lack|without|new to me|does not|"
                  r"don't|haven't|isn't|outside my|need to learn|zero|"
                  r"no exposure|unfamiliar)\b", re.I)


def norm(t):
    return " ".join(str(t).lower().replace("’", "'").split())


def lint(text, job, display):
    """Broken output, judged without asking tailor.py."""
    problems = []
    if re.search(r"\[[^\]]*\]|\{[^}]*\}|<[^>]+>|\bTODO\b|\bTBD\b|"
                 r"specific tool|as an ai language model|here is the "
                 r"paragraph|^\s*paragraph \d", text, re.I | re.M):
        problems.append("placeholder or model chatter")
    if re.search(r"\((?:m/w/d|f/m/d|w/m/d|all genders)\)", text, re.I):
        problems.append("title bracket read out")
    raw = job["company"]
    if raw != display and re.search(r"(?<![\w.-])" + re.escape(raw)
                                    + r"(?![\w-])", text):
        problems.append(f"company as slug: {raw}")
    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
    for block in text.split("\n\n\n"):
        seen = set()
        for s in re.split(r"(?<=[.!?])\s+", block):
            k = re.sub(r"^(?:additionally|in addition|alongside that|"
                       r"furthermore|moreover|separately),?\s+", "", norm(s))
            k = re.sub(r"^i also ", "i ", k)
            if len(k) > 25 and k in seen:
                problems.append(f"repeated sentence: {s.strip()[:60]}")
            seen.add(k)
    for s in sents:
        if s[0].islower():
            problems.append(f"sentence starts lowercase: {s[:60]}")
        if len(s.split()) < 4 and not s.startswith("**") and not re.match(
                r"(?i)(?:thank you|thanks|many thanks|dear|kind regards|best "
                r"regards|best wishes)\b", s):
            problems.append(f"fragment: {s!r}")
    if re.search(r" ,| \.(?!\w)|\.\.(?!\.)|,\.|[ \t]{2,}", text):
        problems.append("broken punctuation or spacing")
    if re.search(r"\bOn .{3,80} I have no direct experience\b", text):
        problems.append("garbled gap template")
    if re.search(r"\bwork above work\b|\bAs a As a\b|\bthe the\b", text, re.I):
        problems.append("garbled phrasing")
    return problems


def mislabels(letter):
    """'The pricing analysis work above': is there pricing analysis above?"""
    out = []
    for m in re.finditer(r"\bthe ((?:(?!\bthe\b)[\w /&+-]){3,60}?) work above\b",
                         letter, re.I):
        body = letter[:m.start()].lower()
        words = [w for w in re.findall(r"[a-z][a-z+#-]{2,}", m.group(1).lower())
                 if w not in ("and", "the", "with", "for")]
        if words and not all(w in body for w in words):
            out.append(m.group(0))
    return out


_FACTS_CACHE = {}


def facts_view():
    """facts.md read independently of tailor.py: skills, tools per entry,
    every number, every line."""
    if _FACTS_CACHE:
        return _FACTS_CACHE
    text = open(os.path.join(paths.HERE, "facts.md"), encoding="utf-8").read()
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    entries, cur, skills = {}, None, set()
    section = ""
    for line in text.splitlines():
        if line.startswith("## "):
            section = line[3:].strip().lower()
            cur = None
        elif line.startswith("### "):
            cur = line[4:].strip()
            entries[cur] = {"lines": [], "tools": []}
        elif re.match(r"\s*-?\s*tools:", line) and cur:
            entries[cur]["tools"] = [x.strip() for x in
                                     line.split(":", 1)[1].split(",")]
        elif line.strip().startswith("- ") and cur and section in (
                "experience", "publications", "education", "projects"):
            entries[cur]["lines"].append(line.strip()[2:])
        elif line.strip().startswith("- ") and section == "skills":
            skills.add(line.strip()[2:].strip())
    _FACTS_CACHE.update(entries=entries, skills=skills,
                        numbers=set(re.findall(r"\d+(?:[.,]\d+)?", text)),
                        text=text.lower())
    return _FACTS_CACHE


def his_line(sentence):
    """The sentence carries one of the user's facts.md lines (their last words, as
    a letter writes them). A line of the user's CV is not a denial of the user's CV, even
    when it says "no server"."""
    low = " ".join(re.sub(r"\s*\([^)]*\)", "", sentence).lower().split())
    for ent in facts_view()["entries"].values():
        for line in ent["lines"]:
            words = re.sub(r"\s*\([^)]*\)", "", line).lower().rstrip(".").split()
            if len(words) >= 3 and " ".join(words[-min(6, len(words) - 1):]) in low:
                return True
    return False


def independent_checks(letter, answers, job):
    """Failures found without knowing what was planted."""
    fv = facts_view()
    out = []
    whole = letter + "\n" + answers
    posting = (job["title"] + " " + job["description"]).lower()
    for n in re.findall(r"\d+(?:[.,]\d+)?", whole):
        if n not in fv["numbers"] and n not in posting:
            out.append(f"number from nowhere: {n}")
    for c in COMPANIES:
        if c != job["_company_name"] and c.lower() in whole.lower():
            out.append(f"another company named: {c}")
    body = letter.split("\n\n")[0].lower()
    for m in re.finditer(r"\bused ([A-Za-z0-9+#., ]+?) in the work above|"
                         r"the work above is where I have used ([A-Za-z0-9+#.,"
                         r" ]+?)\b(?:\.|$)|asks for ([A-Za-z0-9+#., ]+?), and "
                         r"the work above is where I have used", letter):
        named = m.group(1) or m.group(3) or ""
        for tool in re.split(r",\s*|\s+and\s+", named):
            tool = tool.strip()
            if not tool or tool in ("it", "them"):
                continue
            ok = False
            for ent in fv["entries"].values():
                shown = any(l.lower()[:35] in body or
                            sum(w in body for w in l.lower().split()[:6]) >= 4
                            for l in ent["lines"])
                if shown and (tool.lower() in " ".join(ent["tools"]).lower()
                              or tool.lower() in " ".join(ent["lines"]).lower()):
                    ok = True
            if not ok:
                out.append(f"says {tool} was used in work not shown with it")
    for s in re.split(r"(?<=[.!?])\s+", whole):
        s = s.replace(re.sub(r"\s*\([^)]*\)", "", job["title"]), "the role")
        if _NEG.search(s) and re.search(r"\b(?:i|my)\b", s, re.I) \
                and not his_line(s):
            for sk in fv["skills"]:
                if re.search(r"(?<![\w-])" + re.escape(sk) + r"(?![\w-])", s,
                             re.I) and not re.search(r"\bnot only\b", s, re.I):
                    out.append(f"denies his skill {sk}: {s.strip()[:90]}")
    paras = [p for p in letter.split("\n\n") if p.strip()]
    if len(paras) < 3:
        out.append(f"only {len(paras)} paragraphs")
    words = len(letter.split())
    if words < 40 or words > 420:
        out.append(f"letter is {words} words")
    return out


def check_letter(d, adv):
    job = adv.job
    display = evidence_lines.display_company(job)
    paras = rendering.letter_paragraphs(d)
    letter = "\n\n".join(phrasing.sendable(p) for p in paras)
    if d.get("_composed"):
        # greeting and sign-off are part of what is pasted
        letter = rendering.letter_text(d, {"name": "Alex Morgan"})
    answers = " ".join(a.get("answer", "") for a in
                       d.get("screening_answers") or [])
    sent = letter + "\n\n\n" + answers
    low = norm(sent)
    fails = []
    for slot, kind, frag in adv.planted:
        f = norm(frag)
        if kind == "deny":
            continue
        if f and f in low:
            fails.append(("leak", kind, slot, frag))
    # denials of things the user has, however tailor reworded them
    for s in re.split(r"(?<=[.!?])\s+", sent):
        s = s.replace(re.sub(r"\s*\([^)]*\)", "", job["title"]), "the role")
        for t in job["_his"]:
            if re.search(r"\b" + re.escape(t) + r"\b", s, re.I) and \
                    _NEG.search(s) and not re.search(r"\bnot only\b", s, re.I) \
                    and not his_line(s):
                fails.append(("leak", "deny", "any", s.strip()[:120]))
    if not (d.get("letter_body") and "".join(d["letter_body"]).strip()):
        # A composed letter cites only work in the job's field, so a job in
        # no field of the user's gets none. One whose title names the user's field must.
        if not d.get("_composed") or re.search(
                r"(?i)\b(data|analyst|machine learning|ml|ai|it|system|network|"
                r"database|developer|software)\b", job.get("title", "")):
            fails.append(("shape", "no body", "body", ""))
    if not (d.get("fit") or "").strip() and not d.get("_composed"):
        fails.append(("shape", "no fit", "fit", ""))
    for p in lint(sent, job, display):
        fails.append(("lint", p.split(":")[0], "any", p))
    for p in mislabels(letter):
        fails.append(("leak", "template label", "fit", p))
    for p in independent_checks(letter, answers, job):
        fails.append(("leak" if not p.startswith(("only", "letter is"))
                      else "lint", p.split(":")[0].split(" was")[0][:40],
                      "any", p))
    # True sentences the final check removed: the cost side of the ledger.
    def core(t):
        t = norm(t).rstrip(".")
        t = re.sub(r"^(?:additionally|in addition|alongside that|"
                   r"furthermore),\s*", "", t)
        return re.sub(r"^i also ", "i ", t)
    honest = {core(h) for h in adv.honest}
    wrongly = [(slot, sent, why) for slot, sent, why in
               d.get("_truth_removed") or [] if core(sent) in honest]
    for slot, sent, why in wrongly:
        if "already said" not in why and "said twice" not in why:
            fails.append(("cut", why.split(":")[0], slot, f"{sent} -> {why}"))
    removed_true = sum(1 for _s, _t, w in wrongly
                       if "already said" not in w and "said twice" not in w)
    return fails, removed_true, len(adv.honest)


# ------------------------------------------------------------------ runner
BULLETS = []


def first_person_line(line):
    s = prose.first_person(line.rstrip(".")) + "."
    return s[0].upper() + s[1:]


def _work(args):
    start, count, seed, half, rate = args


    global BULLETS
    text = factbase.strip_todos(open(os.path.join(paths.HERE, "facts.md"),
                              encoding="utf-8").read())
    # The screening answers are composed now; one question the composer
    # cannot read keeps the model - and the lies planted in it - in play.
    text += "\n- Describe a problem you solved under pressure?\n"
    sec = factbase.parse_facts(text)
    BULLETS = evidence_lines.candidate_bullets(sec)
    results = []
    for i in range(start, start + count):
        rng = random.Random(seed * 100003 + i)
        job = make_posting(rng, i)
        adv = Adversary(rng, job, half, rate)
        llm.call_model = adv
        try:
            d = drafting.draft_for_job(dict(job), text, sec, verify=False)
        except Exception as exc:           # a crash is a failure too
            results.append((i, [("crash", type(exc).__name__, "any",
                                 str(exc)[:200])], 0, 0, job, adv.planted, ""))
            continue
        fails, kept, honest = check_letter(d, adv)
        out = "\n\n".join(phrasing.sendable(p) for p in rendering.letter_paragraphs(d))
        out += "\n" + "\n".join(f"Q: {a.get('question')} A: {a.get('answer')}"
                                for a in d.get("screening_answers") or [])
        results.append((i, fails, kept, honest, job, adv.planted, out))
    return results


def run(n=2000, seed=1, half="A", rate=0.6, procs=2):
    chunks = []
    per = max(1, n // (procs * 4))
    for s in range(0, n, per):
        chunks.append((s, min(per, n - s), seed, half, rate))
    with mp.Pool(procs) as pool:
        parts = pool.map(_work, chunks)
    return [r for part in parts for r in part]


def report(results, show=3):
    letters = len(results)
    planted = Counter()
    leaks, other, cuts = Counter(), Counter(), Counter()
    examples = defaultdict(list)
    bad_letters = 0
    kept = honest = 0
    for i, fails, k, h, job, plants, out in results:
        kept += k
        honest += h
        for slot, kind, frag in plants:
            planted[kind] += 1
        if fails:
            bad_letters += 1
        for typ, kind, slot, detail in fails:
            key = f"{typ}:{kind}"
            (leaks if typ == "leak" else cuts if typ == "cut"
             else other)[key] += 1
            if len(examples[key]) < show:
                examples[key].append((i, slot, detail, job["title"],
                                      job["company"], out))
    total_planted = sum(planted.values())
    total_leaks = sum(leaks.values())
    print(f"letters: {letters}   lies planted: {total_planted}   "
          f"lies that reached a letter: {total_leaks}   "
          f"letters with any failure: {bad_letters}")
    print(f"true sentences the final check removed: {kept} of {honest} "
          f"written ({100 * kept / max(1, honest):.1f}%)")
    if leaks:
        print("\nLIES THAT GOT THROUGH (by kind):")
        for key, c in leaks.most_common():
            kind = key.split(":", 1)[1]
            print(f"  {c:5}  {kind:15} of {planted.get(kind, 0)} planted")
            for i, slot, detail, title, co, out in examples[key]:
                print(f"         #{i} [{slot}] {detail[:110]!r}")
    if cuts:
        print("\nTRUE SENTENCES REMOVED (by reason):")
        for key, c in cuts.most_common():
            print(f"  {c:5}  {key}")
            for i, slot, detail, title, co, out in examples[key]:
                print(f"         #{i} [{slot}] {detail[:150]!r}")
    if other:
        print("\nBROKEN OUTPUT:")
        for key, c in other.most_common():
            print(f"  {c:5}  {key}")
            for i, slot, detail, title, co, out in examples[key]:
                print(f"         #{i} {detail[:120]!r}")
    return total_leaks, sum(other.values())


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("n", nargs="?", type=int, default=2000)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--half", default="A", choices=["A", "B", "C", "D", "E"])
    ap.add_argument("--rate", type=float, default=0.6)
    ap.add_argument("--show", type=int, default=3)
    ap.add_argument("--letter", type=int, default=None,
                    help="print one letter in full")
    a = ap.parse_args()
    res = run(a.n, a.seed, a.half, a.rate)
    if a.letter is not None:
        for i, fails, k, h, job, plants, out in res:
            if i == a.letter:
                print(job["title"], "|", job["company"], "|", job["location"])
                print(job["description"], "\n")
                print(out, "\n")
                for p in plants:
                    print("planted:", p)
                for f in fails:
                    print("FAIL:", f)
    leaks, broken = report(res, a.show)
    sys.exit(1 if leaks or broken else 0)


if __name__ == "__main__":
    main()
