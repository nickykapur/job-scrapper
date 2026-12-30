"""What counts as a "software engineering or related" job, and how jobs are
grouped on the page.

Built from all 2,045 live Konzerta Panama ads (Dec 2026): each term below
was checked against every ad title. Terms that also matched lots of non-tech
jobs are only used as phrases, e.g. "desarrollador web" (bare "desarrollador"
is mostly "Desarrollador de Negocios"), "arquitecto de soluciones" (bare
"arquitecto" is mostly building architects), "soporte tecnico" (bare
"soporte" includes "Soporte Técnico Automotriz"), "redes e infraestructura"
(bare "redes" is mostly "redes sociales").

A job is listed when:
  - its title contains a category term (first matching category wins), or
  - Konzerta filed it under "Tecnología, Sistemas y Telecomunicaciones"
    (area 19) -> "Other tech" if no category term matched,
and its title contains none of EXCLUDE. Matching ignores case and accents and
uses whole words.
"""

KONZERTA_TECH_AREA = 19

CATEGORIES = {
    "software": {
        "name": "Software & web",
        "title": [
            "software", "developer", "developers", "programador", "programadora",
            "desarrollador de software", "desarrolladora de software", "desarrollador web",
            "desarrolladora web", "desarrollador de web", "analista desarrollador",
            "desarrollador full stack", "desarrollador frontend", "desarrollador backend",
            "desarrollador movil", "full stack", "fullstack", "frontend", "front end",
            "backend", "back end", "javascript", "java", "python", "react", "angular",
            "android", "ios", "mobile", "ingeniero de desarrollo", "ingeniero senior de desarrollo",
            "especialista de desarrollo", "devops", "sre", "site reliability", "salesforce developer",
        ],
        "linkedin": ["software engineer", "desarrollador", "full stack developer", "devops"],
    },
    "data": {
        "name": "Data & AI",
        "title": [
            "datos", "data", "data scientist", "data engineer", "data analyst", "bi",
            "business intelligence", "inteligencia de negocios", "power bi", "sql", "analitica",
            "analytics", "inteligencia artificial", "ia", "ai", "machine learning",
            "ia generativa", "big data",
        ],
        "linkedin": ["data analyst", "data engineer"],
    },
    "infra": {
        "name": "Infrastructure, cloud & security",
        "title": [
            "infraestructura de ti", "infraestructura tecnologica", "infraestructura y tecnologia",
            "redes e infraestructura", "especialista de redes", "ingeniero de redes",
            "administrador de redes", "network engineer", "administrador de sistemas",
            "sistemas windows", "linux", "cloud", "nube", "aws", "azure", "gcp",
            "ciberseguridad", "ciberriesgo", "cybersecurity", "seguridad informatica",
            "seguridad de la informacion", "seguridad de informacion", "seguridad de sistemas",
            "identity and access", "telecomunicaciones", "telecommunication", "telecom",
            "sap security", "sap basis", "consultor sap", "sap abap", "arquitecto de soluciones",
            "arquitecta de soluciones", "arquitecto de software", "arquitecto de infraestructura",
            "arquitecta de infraestructura", "arquitecto de preventa ti", "arquitectura e integracion",
            "auditor de sistemas", "auditora de sistemas", "auditoria en seguridad de sistemas",
            "ingeniero de sistemas", "ingeniera de sistemas", "analista de sistemas",
        ],
        "linkedin": ["cybersecurity", "cloud engineer"],
    },
    "support": {
        "name": "IT support",
        "title": [
            "soporte tecnico", "soporte ti", "soporte it", "it support", "help desk", "helpdesk",
            "mesa de ayuda", "service desk", "analista de soporte", "tecnico de soporte",
            "soporte de aplicaciones", "analista soporte", "ti", "it",
        ],
        "linkedin": ["IT support", "soporte tecnico"],
    },
    "qa": {
        "name": "QA & testing",
        "title": [
            "qa tester", "tester", "testing", "quality assurance", "qa engineer", "qa analyst",
            "analista qa", "pruebas de software", "automatizacion de pruebas",
        ],
        "linkedin": ["QA tester"],
    },
    "product": {
        "name": "Product & projects",
        "title": [
            "product owner", "product manager", "scrum master", "agile coach", "ux", "ui",
            "ux ui", "transformacion digital", "analista de aplicaciones",
            "aplicaciones empresariales", "aplicaciones ti",
        ],
        "linkedin": ["product owner"],
    },
}

# Terms that only mean "tech" inside Konzerta's tech area (elsewhere they are
# mostly construction projects or civil infrastructure).
IN_TECH_AREA = {
    "product": ["project manager", "project management", "gestor de proyecto",
                "gestor de proyectos", "coordinador de proyectos", "coordinador de proyecto",
                "gestor de la demanda", "lider tecnico"],
    "infra": ["infraestructura", "redes", "red", "sistemas especiales", "arquitecto de soluciones"],
}

OTHER = {"other": {"name": "Other tech"}}

# Never listed, even inside Konzerta's tech area.
EXCLUDE = [
    "automotriz", "incendio", "incendios", "alarma", "gases medicinales", "redes sociales",
    "linea blanca", "telefonico", "call center", "atencion al cliente", "cuentas por pagar",
    "planilla", "seguridad electronica", "reparacion de equipos", "catalogo",
    "desarrollador de negocios", "desarrollador de mercado", "desarrollador de marcas",
    "community manager", "qa qc",
]

# LinkedIn has no "all jobs" feed and refuses after one or two searches in a
# row ("429 too many requests"), so it gets ONE search that ORs the tech terms
# together; its results still go through the same title filter. If LinkedIn
# ever stops honouring OR (no results and no 429), the fallback search runs.
LINKEDIN_QUERY = " OR ".join(
    f'"{t}"' if " " in t else t for t in [
        "software", "developer", "desarrollador", "programador", "devops", "full stack",
        "frontend", "backend", "data engineer", "data analyst", "analista de datos",
        "data scientist", "business intelligence", "QA", "tester", "soporte tecnico",
        "IT support", "help desk", "cybersecurity", "ciberseguridad", "cloud",
        "infraestructura TI", "product owner", "scrum master", "ingeniero de sistemas", "TI",
    ])
LINKEDIN_FALLBACK = ["software engineer"]
