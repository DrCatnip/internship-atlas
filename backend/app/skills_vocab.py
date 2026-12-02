from __future__ import annotations

import re


SKILLS_VERSION = "skills-2"

# Ambiguous short/common names (including Go, R, C, Excel, Spark, and Swift)
# require technical context; only unmistakable aliases match without context.
SKILL_VOCAB: dict[str, tuple[str, ...]] = {
    # Languages
    "python": ("py",),
    "java": ("java programming", "java language", "java developer", "java engineer", "jvm", "jdk"),
    "javascript": ("js", "ecmascript", "es6"),
    "typescript": (),
    "go": ("golang",),
    "rust": ("rust programming", "rust language", "rust developer", "rust engineer"),
    "c": ("ansi c", "c programming", "c language", "c developer", "c99", "c11", "c17"),
    "c++": ("cpp", "cplusplus"),
    "c#": ("csharp",),
    ".net": ("dotnet", "dot net"),
    "ruby": ("ruby language", "ruby programming", "ruby developer", "rubygems"),
    "php": (),
    "swift": ("swift programming", "swift language", "swift developer", "swiftui"),
    "kotlin": (),
    "scala": ("scala language", "scala programming", "scala developer"),
    "r": ("r language", "r programming", "rstudio", "cran", "tidyverse", "r shiny"),
    "dart": ("dart language", "dart programming", "flutter"),
    "perl": ("perl language", "perl programming", "perl script"),
    "lua": (),
    "haskell": (),
    "elixir": (),
    "erlang": (),
    "clojure": (),
    "f#": ("fsharp",),
    "visual basic": ("vb", "vb.net", "visual basic .net", "vbnet"),
    "objective-c": ("objective c", "objc"),
    "assembly": ("asm", "assembly language"),
    "fortran": (),
    "cobol": (),
    "groovy": ("groovy language", "groovy programming"),
    "julia": ("julia language", "julia programming", "julia code"),
    "solidity": (),
    "prolog": (),
    "sql": ("structured query language",),
    "html": ("html5",),
    "css": ("css3",),
    "bash": ("bash scripting", "bash script", "bash shell"),
    "powershell": ("pwsh", "windows powershell"),
    "shell": ("shell scripting", "shell script", "shell scripting language"),
    "pl/sql": ("plsql",),
    "graphql": ("graph ql",),
    "protobuf": ("protocol buffers", "proto3"),
    "wasm": ("webassembly",),

    # Web/backend frameworks
    "fastapi": (),
    "django": (),
    "flask": ("flask framework", "flask app", "flask api"),
    "node.js": ("nodejs", "node"),
    "express.js": ("express", "expressjs"),
    "nestjs": ("nest.js", "nest js"),
    "koa.js": ("koa", "koajs"),
    "hapi.js": ("hapi", "hapijs"),
    "spring": ("spring framework", "spring mvc", "spring data"),
    "spring boot": ("springboot",),
    "asp.net": ("aspnet", "asp.net core", "aspnet core"),
    "rails": ("ruby on rails", "ror"),
    "laravel": (),
    "symfony": (),
    "codeigniter": (),
    "phoenix framework": ("phoenix", "elixir phoenix"),
    "actix web": ("actix-web", "actix"),
    "gin": ("gin-gonic", "gin framework"),
    "echo": ("echo framework", "labstack echo"),
    "fiber": ("gofiber", "go fiber"),
    "asp.net core": ("aspnetcore",),
    "blazor": (),
    "next.js": ("nextjs", "next js"),
    "nuxt.js": ("nuxtjs", "nuxt"),
    "sveltekit": ("svelte kit",),
    "remix": ("remix.run",),
    "astro": ("astro.build",),
    "gatsby": ("gatsbyjs",),
    "strapi": (),
    "wordpress": ("wp",),
    "drupal": (),
    "magento": ("adobe commerce",),
    "shopify": ("shopify liquid",),
    "woocommerce": (),
    "spring cloud": (),
    "quarkus": (),
    "micronaut": (),
    "ktor": (),
    "sails.js": ("sailsjs", "sails"),

    # Frontend
    "react": ("reactjs", "react.js"),
    "vue.js": ("vue", "vuejs"),
    "angular": ("angularjs", "angular framework"),
    "svelte": (),
    "ember.js": ("ember", "emberjs"),
    "backbone.js": ("backbone", "backbonejs"),
    "jquery": ("jquery.js",),
    "redux": ("redux toolkit",),
    "webpack": (),
    "vite": (),
    "babel": ("babel.js",),
    "postcss": (),
    "sass": ("scss",),
    "less": ("less css",),
    "tailwind css": ("tailwind",),
    "bootstrap": ("bootstrap css",),
    "material ui": ("mui",),
    "chakra ui": ("chakra",),
    "ant design": ("antd",),
    "storybook": (),

    # Databases and storage
    "postgresql": ("postgres", "postgres db"),
    "mysql": ("my sql",),
    "mariadb": (),
    "sqlite": ("sqlite3",),
    "mongodb": ("mongo db", "mongo"),
    "redis": (),
    "elasticsearch": ("elastic search",),
    "opensearch": ("open search",),
    "cassandra": ("apache cassandra",),
    "dynamodb": ("dynamo db", "amazon dynamodb"),
    "oracle database": ("oracle db", "oracle"),
    "microsoft sql server": ("sql server", "mssql"),
    "snowflake": ("snowflake database",),
    "bigquery": ("big query", "google bigquery"),
    "redshift": ("amazon redshift",),
    "clickhouse": ("click house",),
    "neo4j": ("neo 4j",),
    "influxdb": ("influx db",),
    "cockroachdb": ("cockroach db",),
    "firestore": ("google firestore",),
    "supabase": (),
    "prisma": ("prisma orm",),
    "sqlalchemy": ("sql alchemy",),
    "hibernate": ("hibernate orm",),
    "entity framework": ("ef core", "entity framework core"),
    "sequelize": ("sequelize orm",),
    "typeorm": ("type orm",),
    "mongoose": ("mongoose odm",),
    "knex.js": ("knex", "knexjs"),

    # Data engineering and big data
    "spark": ("apache spark", "pyspark", "spark sql", "spark streaming", "spark dataframe"),
    "hadoop": ("apache hadoop", "hdfs",),
    "kafka": ("apache kafka",),
    "airflow": ("apache airflow",),
    "dbt": ("data build tool",),
    "flink": ("apache flink",),
    "databricks": ("azure databricks",),
    "hive": ("apache hive",),
    "presto": ("prestodb", "presto db"),
    "trino": ("trinodb",),
    "kinesis": ("amazon kinesis",),
    "event hubs": ("azure event hubs",),
    "pub/sub": ("google pubsub", "google cloud pub/sub"),
    "dataflow": ("google dataflow", "apache beam dataflow"),
    "glue": ("aws glue", "amazon glue"),
    "emr": ("aws emr", "amazon emr"),
    "fivetran": (),
    "airbyte": (),
    "meltano": (),
    "dagster": (),
    "prefect": (),

    # Data analysis and visualization
    "pandas": ("python pandas",),
    "numpy": ("num py",),
    "matplotlib": ("matplotlib.pyplot",),
    "seaborn": ("python seaborn",),
    "tableau": ("tableau desktop",),
    "power bi": ("powerbi", "microsoft power bi"),
    "excel": ("microsoft excel", "ms excel", "xlsx"),
    "jupyter": ("jupyter notebook", "jupyterlab",),
    "scipy": ("sci py",),
    "plotly": ("plotly.py",),
    "ggplot2": ("ggplot",),
    "looker": ("looker studio", "google looker"),
    "superset": ("apache superset",),
    "grafana": (),
    "kibana": (),
    "stata": (),
    "matlab": ("mat lab",),

    # Machine learning and AI
    "machine learning": (),
    "deep learning": (),
    "scikit-learn": ("sklearn", "scikit learn"),
    "pytorch": ("torch",),
    "tensorflow": ("tf",),
    "keras": ("keras 3",),
    "nlp": ("natural language processing",),
    "computer vision": (),
    "llms": ("large language models", "large language model",),
    "mlops": ("machine learning operations",),
    "opencv": ("open cv",),
    "xgboost": ("xg boost",),
    "lightgbm": ("light gbm",),
    "catboost": ("cat boost",),
    "jax": ("google jax",),
    "transformers": ("hugging face transformers", "huggingface transformers"),
    "hugging face": ("huggingface",),
    "sentence transformers": ("sentence-transformers",),
    "spacy": ("spaCy",),
    "nltk": ("natural language toolkit",),
    "mlflow": ("ml flow",),
    "weights & biases": ("wandb", "weights and biases"),
    "dvc": ("data version control",),
    "kubeflow": ("kube flow",),
    "langchain": ("lang chain",),
    "llamaindex": ("llama index", "llama-index"),
    "semantic kernel": ("microsoft semantic kernel",),
    "openai api": ("openai api", "chatgpt api"),
    "anthropic api": ("claude api",),
    "generative ai": ("genai", "gen ai"),
    "retrieval augmented generation": ("rag",),
    "prompt engineering": ("prompt design",),
    "vector databases": ("vector db", "vector database"),
    "reinforcement learning": (),
    "time series analysis": ("time-series analysis",),
    "statistical modeling": ("statistical modelling",),
    "feature engineering": (),
    "model evaluation": ("model validation",),
    "model serving": ("inference serving",),
    "data labeling": ("data annotation",),

    # Cloud and DevOps
    "aws": ("amazon web services",),
    "azure": ("microsoft azure",),
    "gcp": ("google cloud platform", "google cloud"),
    "docker": ("docker engine",),
    "kubernetes": ("k8s", "kube"),
    "terraform": ("hashicorp terraform",),
    "ci/cd": ("continuous integration", "continuous delivery", "continuous deployment"),
    "linux": ("gnu/linux",),
    "cloud run": ("google cloud run",),
    "cloudflare": ("cloudflare workers",),
    "heroku": (),
    "vercel": (),
    "netlify": (),
    "digitalocean": ("digital ocean",),
    "cloudformation": ("aws cloudformation",),
    "pulumi": (),
    "ansible": (),
    "istio": (),
    "envoy": ("envoy proxy",),
    "linkerd": (),
    "helm": ("helm charts",),
    "argocd": ("argo cd", "argo cd"),
    "flux cd": ("fluxcd",),
    "github actions": ("gh actions",),
    "gitlab ci": ("gitlab pipelines",),
    "jenkins": (),
    "circleci": ("circle ci",),
    "buildkite": (),
    "tekton": ("tekton pipelines",),
    "prometheus": (),
    "opentelemetry": ("open telemetry", "otel"),
    "datadog": ("datadog monitoring",),
    "new relic": ("newrelic",),
    "sentry": ("sentry.io",),
    "nginx": ("engine x",),
    "caddy": ("caddy server",),
    "serverless": ("serverless framework",),
    "aws lambda": ("lambda functions",),
    "azure functions": ("microsoft azure functions",),
    "cloud architecture": ("cloud-native architecture",),
    "site reliability engineering": ("sre",),
    "infrastructure as code": ("iac",),
    "containerization": ("container orchestration",),

    # Testing
    "pytest": ("py.test",),
    "unittest": ("python unittest",),
    "jest": ("jestjs",),
    "mocha": ("mochajs",),
    "playwright": ("microsoft playwright",),
    "cypress": ("cypress.io",),
    "selenium": ("selenium webdriver",),
    "junit": ("junit 5",),
    "testng": ("test ng",),
    "robot framework": ("robotframework",),
    "k6": ("grafana k6",),
    "postman": ("postman api testing",),
    "integration testing": (),
    "unit testing": (),
    "end-to-end testing": ("e2e testing",),
    "test automation": ("automated testing",),

    # Security
    "owasp": ("owasp top 10",),
    "application security": ("appsec",),
    "penetration testing": ("pentesting", "pen testing"),
    "vulnerability assessment": ("vulnerability scanning",),
    "threat modeling": ("threat modelling",),
    "cryptography": ("crypto",),
    "tls": ("transport layer security",),
    "oauth": ("oauth 2.0", "oauth2"),
    "openid connect": ("oidc",),
    "saml": (),
    "jwt": ("json web token", "json web tokens"),
    "iam": ("identity and access management",),
    "sso": ("single sign-on", "single sign on"),
    "rbac": ("role-based access control",),
    "zero trust": ("zero-trust security",),
    "siem": ("security information and event management",),
    "burp suite": ("burp",),
    "wireshark": (),
    "nmap": (),
    "snyk": (),
    "sonarqube": ("sonar qube",),
    "sast": ("static application security testing",),
    "dast": ("dynamic application security testing",),
    "secure coding": ("secure software development",),

    # Mobile
    "ios": ("apple ios",),
    "android": ("android sdk",),
    "react native": ("reactnative",),
    "flutter": ("flutter framework",),
    "xamarin": (),
    "maui": (".net maui", "dotnet maui"),
    "ionic": ("ionic framework",),
    "cordova": ("apache cordova",),
    "expo": ("expo react native",),
    "swiftui": ("swift ui",),
    "jetpack compose": ("android compose",),
    "mobile app development": ("mobile development",),

    # Version control and tools
    "git": ("git version control",),
    "github": ("github.com",),
    "gitlab": ("git lab",),
    "bitbucket": (),
    "mercurial": ("hg",),
    "subversion": ("svn",),
    "perforce": ("p4",),
    "jira": ("atlassian jira",),
    "confluence": ("atlassian confluence",),
    "linear": ("linear.app",),
    "notion": ("notion.so",),
    "slack": ("slack api",),
    "microsoft teams": ("ms teams",),
    "figma": ("figma design",),
    "visual studio code": ("vscode", "vs code"),
    "visual studio": ("vs 2022", "vs2019"),
    "intellij idea": ("intellij",),
    "pycharm": ("py charm",),
    "eclipse ide": ("eclipse",),
    "vim": ("vi editor",),
    "neovim": ("nvim",),
    "make": ("gnu make", "makefile", "make build system"),
    "cmake": ("cmake build system",),
    "gradle": ("gradle build",),
    "maven": ("apache maven",),
    "npm": ("node package manager",),
    "yarn": ("yarn package manager",),
    "pnpm": (),
    "pip": ("pip package manager",),
    "poetry": ("python poetry",),
    "conda": ("anaconda", "miniconda"),
    "virtualenv": ("virtual env", "venv"),
    "office 365": ("microsoft 365", "m365"),
    "google workspace": ("g suite", "google apps"),
    "rest api": ("rest", "restful", "rest apis"),
    "data analysis": ("data analytics", "data analysing"),
    "machine learning operations": ("ml operations",),
}


def _alias_source(alias: str) -> str:
    parts = alias.split()
    source = r"\s+".join(re.escape(part) for part in parts)
    if alias[-1:].isascii() and alias[-1:].isalpha() and not alias.endswith("s"):
        source += "s?"
    return source


def _compile_aliases(aliases: tuple[str, ...]) -> re.Pattern[str]:
    alternatives = sorted((_alias_source(alias) for alias in aliases), key=len, reverse=True)
    return re.compile(
        r"(?<![A-Za-z0-9_])(?:" + "|".join(alternatives) + r")(?![A-Za-z0-9_])",
        re.IGNORECASE,
    )


_GENERAL_SKILLS = {
    "assembly", "bash", "c", "chef", "computer vision", "dart", "deep learning", "javascript",
    "echo", "excel", "express.js", "fiber", "flask", "gin", "go",
    "helm", "hive", "java", "julia", "linear", "machine learning",
    "make", "node.js", "notion", "pandas", "perl", "phoenix framework",
    "puppet", "r", "rails", "ray", "rest api", "reinforcement learning",
    "ruby", "rust", "scala", "shell", "slack", "spark", "spring", "swift",
    "vault", "nomad", "beam",
}

# Some common single-word aliases are valid only in a technical context.
_AMBIGUOUS_ALIASES = {
    "express.js": {"express"},
    "javascript": {"js"},
    "node.js": {"node"},
    "pandas": {"pandas"},
    "phoenix framework": {"phoenix"},
    "ray": {"ray"},
    "rest api": {"rest"},
}

# Deliberately require nearby language/tooling clues for words that are common
# in ordinary prose; distinctive aliases (for example Golang and RStudio)
# remain independently matchable.
_CONTEXT_SKILLS = {
    "assembly": re.compile(r"\b(?:x86(?:-64)?|arm|aarch64)\s+assembly\b", re.I),
    "bash": re.compile(r"\b(?:bash\s+(?:script|scripting|shell)|(?:shell|write|writing|automation)\s+scripts?\s+in\s+bash)\b", re.I),
    "beam": re.compile(r"\b(?:apache\s+beam|beam\s+pipeline|beam\s+runner)\b", re.I),
    "c": re.compile(r"\b(?:(?:ansi\s+)?c(?:99|11|17)|c\s+(?:programming|language|developer|engineer|programmer|compiler)|(?:skills?|tools?|languages?)\s*:\s*[^.\n]{0,80}\bc\b(?![+#]))\b", re.I),
    "chef": re.compile(r"\b(?:chef\s+(?:infra|server|cookbook|automation)|hashicorp chef|(?:skills?|tools?)\s*:\s*[^.\n]{0,80}\bchef\b)\b", re.I),
    "dart": re.compile(r"\b(?:dart\s+(?:language|programming|developer)|flutter)\b", re.I),
    "echo": re.compile(r"\b(?:echo\s+(?:framework|server|api)|labstack\s+echo|(?:skills?|tools?)\s*:\s*[^.\n]{0,80}\becho\b)\b", re.I),
    "excel": re.compile(r"\b(?:microsoft\s+excel|ms\s+excel|excel\s+(?:spreadsheet|workbook|formula|pivot|vlookup|power\s+query|macro)|(?:spreadsheet|workbook|pivot|vlookup|power\s+query)\s+(?:in|with)\s+excel|xlsx|(?:skills?|tools?)\s*:\s*[^.\n]{0,80}\bexcel\b)\b", re.I),
    "express.js": re.compile(r"\b(?:express(?:\.js)?\s+(?:framework|server|app|api)|node(?:\.js)?\s*(?:/|,)\s*express(?:\.js)?|node(?:\.js)?\s+express|(?:skills?|tools?|stack)\s*:\s*[^.\n]{0,80}\bexpress\b)\b", re.I),
    "fiber": re.compile(r"\b(?:gofiber|go\s+fiber|fiber\s+(?:framework|go|api)|(?:skills?|tools?)\s*:\s*[^.\n]{0,80}\bfiber\b)\b", re.I),
    "flask": re.compile(r"\b(?:flask\s+(?:framework|app|application|api|server)|(?:python|build|built|developed)\s+(?:with|using)?\s*flask)\b", re.I),
    "gin": re.compile(r"\b(?:gin-gonic|gin\s+(?:framework|web|api)|go\s+gin|(?:skills?|tools?)\s*:\s*[^.\n]{0,80}\bgin\b)\b", re.I),
    "go": re.compile(r"\b(?:golang|go\s+(?:language|programming|developer|engineer|code|backend|services?)|(?:written|built|programmed|developed)\s+(?:in|with)\s+go|(?:skills?|languages?|stack)\s*:\s*[^.\n]{0,80}\bgo\b|(?:python|java|javascript|typescript|rust|c\+\+|c#)\s*(?:,\s*(?:and\s+)?|/\s*|&\s*)go(?=\s*(?:[,.;:]|$))|(?:python|java|javascript|typescript|rust|c\+\+|c#)\s*,\s*(?:python|java|javascript|typescript|rust|c\+\+|c#)\s*,\s*(?:and\s+)?go(?=\s*(?:[,.;:]|$)))\b", re.I),
    "helm": re.compile(r"\b(?:helm\s+charts?|kubernetes\s+helm|(?:skills?|tools?)\s*:\s*[^.\n]{0,80}\bhelm\b)\b", re.I),
    "hive": re.compile(r"\b(?:apache\s+hive|hive\s+(?:sql|table|metastore)|(?:skills?|tools?)\s*:\s*[^.\n]{0,80}\bhive\b)\b", re.I),
    "java": re.compile(r"\b(?:java\s+(?:programming|language|developer|engineer|application|applications)|(?:written|built|developed)\s+(?:in|with)\s+java|(?:skills?|languages?|stack)\s*:\s*[^.\n]{0,80}\bjava\b|(?:python|javascript|typescript|rust|c\+\+|c#|go)\s*(?:,\s*(?:and\s+)?|/\s*|&\s*)java(?=\s*(?:[,.;:]|$))|java\s*(?:,\s*(?:and\s+)?|/\s*|&\s*)(?:python|javascript|typescript|rust|c\+\+|c#|go)\b|java\s*,\s*and\s+go(?=\s*(?:[,.;:]|$))|jvm|jdk)\b", re.I),
    "javascript": re.compile(r"\b(?:javascript|ecmascript|es\d+|js\s+(?:framework|library|runtime|developer|programming|code)|(?:skills?|languages?|stack)\s*:\s*[^.\n]{0,80}\bjs\b)\b", re.I),
    "julia": re.compile(r"\b(?:julia\s+(?:language|programming|code|package|developer)|julia\s+repl)\b", re.I),
    "linear": re.compile(r"\b(?:linear\.app|linear\s+(?:issue|project|ticket)\s+(?:tracking|management)|(?:skills?|tools?)\s*:\s*[^.\n]{0,80}\blinear\b)\b", re.I),
    "make": re.compile(r"\b(?:gnu\s+make|makefile|make\s+build\s+system)\b", re.I),
    "node.js": re.compile(r"\b(?:node\.js|nodejs|node\s+(?:runtime|server|developer|programming|application|package)|(?:skills?|tools?|stack)\s*:\s*[^.\n]{0,80}\bnode\b)\b", re.I),
    "notion": re.compile(r"\b(?:notion\s+(?:workspace|api|database|documentation)|(?:skills?|tools?)\s*:\s*[^.\n]{0,80}\bnotion\b)\b", re.I),
    "pandas": re.compile(r"\b(?:python\s+pandas|pandas\s+(?:dataframes?|library|analysis)|(?:data|analysis)\s+(?:work|analysis)\s+with\s+pandas|(?:analy[sz](?:e|ing|ed)|analy[sz]ing)\s+(?:data|results)\s+with\s+pandas|(?:with|using)\s+pandas|(?:skills?|tools?)\s*:\s*[^.\n]{0,80}\bpandas\b)\b", re.I),
    "perl": re.compile(r"\b(?:perl\s+(?:language|programming|script|developer)|(?:write|written|built)\s+in\s+perl)\b", re.I),
    "phoenix framework": re.compile(r"\b(?:phoenix\s+(?:framework|elixir|application)|elixir\s+phoenix|(?:skills?|tools?)\s*:\s*[^.\n]{0,80}\bphoenix\b)\b", re.I),
    "puppet": re.compile(r"\b(?:puppet\s+(?:enterprise|manifest|module|configuration)|(?:skills?|tools?)\s*:\s*[^.\n]{0,80}\bpuppet\b)\b", re.I),
    "r": re.compile(r"\b(?:r\s+(?:language|programming|script|package|developer|studio)|rstudio|cran|tidyverse|shiny\s+for\s+r|(?:skills?|languages?|stack)\s*:\s*[^.\n]{0,80}\br\b)\b", re.I),
    "rails": re.compile(r"\b(?:ruby\s+on\s+rails|rails\s+(?:framework|application|app|developer)|(?:skills?|tools?)\s*:\s*[^.\n]{0,80}\brails\b)\b", re.I),
    "ray": re.compile(r"\b(?:ray\.io|ray\s+(?:framework|cluster|tune|serve|actor|dataset)|python\s+ray|(?:skills?|tools?)\s*:\s*[^.\n]{0,80}\bray\b)\b", re.I),
    "ruby": re.compile(r"\b(?:ruby\s+(?:language|programming|developer|engineer)|ruby\s+on\s+rails|rubygems|(?:skills?|tools?|languages?)\s*:\s*[^.\n]{0,80}\bruby\b)\b", re.I),
    "rust": re.compile(r"\b(?:rust\s+(?:language|programming|developer|engineer|code)|(?:written|built|developed|implemented|created|programmed)\s+(?:in|with)\s+rust|wrote\b[^.!?\n]{0,60}\bin\s+rust|(?:skills?|tools?|languages?)\s*:\s*[^.\n]{0,80}\brust\b)\b", re.I),
    "scala": re.compile(r"\b(?:scala\s+(?:language|programming|developer|code)|(?:written|built|developed)\s+in\s+scala)\b", re.I),
    "shell": re.compile(r"\b(?:shell\s+(?:scripting|script|scripts)|(?:bash|zsh|fish)\s+shell)\b", re.I),
    "spark": re.compile(r"\b(?:apache\s+spark|pyspark|spark\s+(?:sql|streaming|dataframe|engine|jobs?)|(?:skills?|tools?)\s*:\s*[^.\n]{0,80}\bspark\b)\b", re.I),
    "spring": re.compile(r"\bspring\s+(?:framework|mvc|data|cloud)\b", re.I),
    "swift": re.compile(r"\b(?:swift\s+(?:language|programming|developer|ui)|swiftui|(?:ios|iphone|ipad)\s+(?:app|development|application)s?\s+(?:in|using|with)\s+swift|(?:skills?|tools?|languages?)\s*:\s*[^.\n]{0,80}\bswift\b)\b", re.I),
    "slack": re.compile(r"\b(?:slack\s+(?:api|workspace|bot|integration)|(?:skills?|tools?)\s*:\s*[^.\n]{0,80}\bslack\b)\b", re.I),
    "vault": re.compile(r"\b(?:hashicorp\s+vault|vault\s+(?:server|secrets|api)|(?:skills?|tools?)\s*:\s*[^.\n]{0,80}\bvault\b)\b", re.I),
    "nomad": re.compile(r"\b(?:hashicorp\s+nomad|nomad\s+(?:cluster|scheduler)|(?:skills?|tools?)\s*:\s*[^.\n]{0,80}\bnomad\b)\b", re.I),
    "computer vision": re.compile(r"\b(?:computer\s+vision|cv\s+(?:model|pipeline|engine|research|project|algorithm)|(?:skills?|tools?)\s*:\s*[^.\n]{0,80}\bcv\b)\b", re.I),
    "machine learning": re.compile(r"\b(?:machine\s+learning|ml\s+(?:models?|pipelines?|ops|engineering|research|algorithms?)|(?:skills?|tools?)\s*:\s*[^.\n]{0,80}\bml\b)\b", re.I),
    "deep learning": re.compile(r"\b(?:deep\s+learning|dl\s+(?:model|framework|research|engineering)|(?:skills?|tools?)\s*:\s*[^.\n]{0,80}\bdl\b)\b", re.I),
    "reinforcement learning": re.compile(r"\b(?:reinforcement\s+learning|rl\s+(?:agent|algorithm|environment|research)|(?:skills?|tools?)\s*:\s*[^.\n]{0,80}\brl\b)\b", re.I),
    "rest api": re.compile(r"\b(?:rest(?:\s+api|\s+apis|\s+service|\s+endpoint|\s+architecture)|(?:skills?|tools?)\s*:\s*[^.\n]{0,80}\brest\b)\b", re.I),
}

_SKILL_PATTERNS = {
    canonical: _compile_aliases((canonical, *aliases))
    for canonical, aliases in SKILL_VOCAB.items()
    if canonical not in _GENERAL_SKILLS
}
_AMBIGUOUS_PATTERNS = {
    canonical: _compile_aliases(tuple(alias for alias in aliases if alias not in _AMBIGUOUS_ALIASES.get(canonical, set()))) if any(alias not in _AMBIGUOUS_ALIASES.get(canonical, set()) for alias in aliases) else None
    for canonical, aliases in SKILL_VOCAB.items()
    if canonical in _GENERAL_SKILLS
}

_LIST_PATTERNS = {
    canonical: _compile_aliases((canonical, *aliases))
    for canonical, aliases in SKILL_VOCAB.items()
}
_LIST_SEPARATOR = re.compile(r"(?:,\s*(?:and\s+)?|/\s*|&\s*|\s*\band\s+)", re.I)


def _ambiguous_skills_in_lists(text: str) -> set[str]:
    candidates = []
    for canonical, pattern in _LIST_PATTERNS.items():
        candidates.extend(
            (match.start(), match.end(), canonical)
            for match in pattern.finditer(text)
        )

    candidates.sort(key=lambda item: (item[0], -(item[1] - item[0]), item[2]))
    non_overlapping = []
    for candidate in candidates:
        if non_overlapping and candidate[0] < non_overlapping[-1][1]:
            continue
        non_overlapping.append(candidate)

    detected = set()
    group = []
    for candidate in non_overlapping:
        if group and not _LIST_SEPARATOR.fullmatch(text[group[-1][1]:candidate[0]]):
            if len(group) > 1 and any(item[2] not in _GENERAL_SKILLS for item in group):
                detected.update(item[2] for item in group if item[2] in _GENERAL_SKILLS)
            group = []
        group.append(candidate)
    if len(group) > 1 and any(item[2] not in _GENERAL_SKILLS for item in group):
        detected.update(item[2] for item in group if item[2] in _GENERAL_SKILLS)
    return detected


def detect_skills(text: str) -> list[str]:
    found = []
    list_context = _ambiguous_skills_in_lists(text)
    for canonical, aliases in SKILL_VOCAB.items():
        if canonical in _GENERAL_SKILLS:
            pattern = _AMBIGUOUS_PATTERNS[canonical]
            matches = pattern.search(text) if pattern else None
            context = _CONTEXT_SKILLS[canonical].search(text)
            if matches or context or canonical in list_context:
                found.append(canonical)
        elif _SKILL_PATTERNS[canonical].search(text):
            found.append(canonical)
    return found
SKILLS = tuple(SKILL_VOCAB)
