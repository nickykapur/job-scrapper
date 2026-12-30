"""Who the job page is for and what each person is looking for.

`title` terms match a job's title. `phrases` (two words or more) also match
inside the description, where single words would catch almost every ad.
`linkedin` are the searches sent to LinkedIn (it has no "all jobs" feed, so
it needs keywords); Konzerta is read in full and filtered here instead.
Matching ignores case and accents.
"""

PROFILES = {
    "divya": {
        "name": "Divya",
        "title": [
            # Product
            "product owner", "product manager", "product coordinator", "gerente de producto",
            "coordinador de producto", "coordinadora de producto", "jefe de producto",
            # Commercial strategy & planning
            "commercial strategy", "commercial planning", "strategic planning", "business strategy",
            "estrategia comercial", "planning comercial", "planeacion comercial",
            "planificacion comercial", "planificacion estrategica",
            # Revenue & network planning
            "revenue management", "revenue manager", "revenue analyst", "network planning",
            "network analyst", "regional planning", "gestion de ingresos", "planificacion de red",
            "planificacion regional", "analista de ingresos", "pricing",
            # Analytics & BI
            "business intelligence", "commercial analyst", "data analyst", "performance analyst",
            "kpi", "inteligencia de negocios", "analista comercial", "analista de datos",
            "analista de desempeno",
            # Sales force effectiveness
            "sales force effectiveness", "sales effectiveness", "sales operations",
            "commercial operations", "efectividad de ventas", "operaciones de ventas",
            "operaciones comerciales", "trade marketing",
            # Process & operations
            "process manager", "process coordinator", "business process", "operations analyst",
            "gerente de procesos", "coordinador de procesos", "analista de operaciones",
            "mejora continua",
            # Budget & financial planning
            "budget planning", "financial planning", "fp&a", "commercial controller",
            "planificacion presupuestaria", "planificacion financiera", "controller comercial",
        ],
        "phrases": [
            "revenue management", "estrategia comercial", "sales force effectiveness",
            "planificacion comercial", "business intelligence", "product owner",
        ],
        "linkedin": [
            "product manager", "product owner", "commercial strategy", "estrategia comercial",
            "revenue management", "business intelligence", "commercial analyst",
            "analista comercial", "sales operations", "financial planning analyst",
            "process manager", "strategic planning",
        ],
    },
    "viresh": {
        "name": "Viresh",
        "title": [
            # Sales & key accounts
            "key account", "sales coordinator", "commercial coordinator", "account executive",
            "business development", "cuentas clave", "coordinador de ventas",
            "coordinadora de ventas", "coordinador comercial", "coordinadora comercial",
            "ejecutivo de cuentas", "ejecutiva de cuentas", "desarrollo de negocios",
            "ejecutivo comercial", "ejecutiva comercial",
            # Customer service (coordinator level and up, not agent roles)
            "customer service manager", "customer service coordinator",
            "customer service supervisor", "client relations", "customer success",
            "coordinador de servicio al cliente", "coordinadora de servicio al cliente",
            "jefe de servicio al cliente", "gerente de servicio al cliente",
            "supervisor de servicio al cliente", "supervisora de servicio al cliente",
            "coordinador servicio al cliente", "relaciones con clientes",
            "coordinador de atencion al cliente", "coordinadora de atencion al cliente",
            "supervisor de atencion al cliente", "supervisora de atencion al cliente",
            "jefe de atencion al cliente", "gerente de atencion al cliente",
            # HR
            "human resources", "hr manager", "talent acquisition", "recruitment", "recruiter",
            "recursos humanos", "rrhh", "adquisicion de talento", "reclutamiento",
            "reclutador", "reclutadora",
            # BI & analytics
            "business intelligence", "commercial analyst", "data analyst", "business analyst",
            "inteligencia de negocios", "analista comercial", "analista de datos",
            "analista de negocios",
            # Operations & supply chain
            "operations coordinator", "supply chain", "logistics coordinator", "industrial engineer",
            "coordinador de operaciones", "coordinadora de operaciones", "cadena de suministro",
            "coordinador de logistica", "coordinadora de logistica", "ingeniero industrial",
            "ingeniera industrial",
        ],
        "phrases": [
            "key account", "cuentas clave", "cadena de suministro", "ingenieria industrial",
            "ingeniero industrial",
        ],
        "linkedin": [
            "key account manager", "sales coordinator", "account executive",
            "business development", "customer service manager", "talent acquisition",
            "recursos humanos", "business analyst", "supply chain coordinator",
            "logistics coordinator", "industrial engineer", "coordinador comercial",
        ],
    },
}
