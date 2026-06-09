"""Popular-package corpus used as the similarity-match target set.

THREAT-MODEL NOTE (this is a knob you own):
Slopsquatting works by registering a name a model is likely to hallucinate —
usually a near-miss of a *popular* package. So name-similarity is only useful
against a set of names worth impersonating. This file is that set.

v0.1 ships a curated set of the most-impersonated / highest-download packages
per ecosystem. It is deliberately small to keep the false-positive rate low.
For production you should replace/extend these with a real top-N-by-downloads
list (e.g. top 5k PyPI, top 5k npm) refreshed on a schedule. Bigger corpus =
more catches AND more noise; that trade-off is your call, not the tool's.
"""

# PyPI distribution names (PEP 503 normalization applied at compare time).
PYPI = {
    "requests", "urllib3", "boto3", "botocore", "setuptools", "certifi", "idna",
    "charset-normalizer", "python-dateutil", "six", "numpy", "pandas", "scipy",
    "pydantic", "click", "flask", "django", "fastapi", "sqlalchemy", "pyyaml",
    "jinja2", "markupsafe", "packaging", "wheel", "pip", "attrs",
    "typing-extensions", "cryptography", "cffi", "pycparser", "aiohttp", "httpx",
    "requests-oauthlib", "protobuf", "grpcio", "pytest", "tox", "virtualenv",
    "pillow", "matplotlib", "scikit-learn", "torch", "tensorflow", "transformers",
    "huggingface-hub", "openai", "anthropic", "langchain", "tqdm", "rich",
    "colorama", "beautifulsoup4", "lxml", "selenium", "scrapy", "celery", "redis",
    "pymongo", "psycopg2", "psycopg2-binary", "sqlparse", "alembic", "gunicorn",
    "uvicorn", "starlette", "werkzeug", "itsdangerous", "python-dotenv", "pyjwt",
    "passlib", "bcrypt", "awscli", "google-cloud-storage", "kubernetes", "docker",
    "paramiko", "ansible", "jsonschema", "marshmallow", "pytz", "arrow",
    "more-itertools", "networkx", "sympy", "seaborn", "plotly", "streamlit",
    "gradio", "opencv-python", "pyarrow", "dask", "joblib", "numba", "regex",
    "nltk", "spacy", "xgboost", "lightgbm", "statsmodels", "boto", "sentry-sdk",
    "google-api-python-client", "azure-storage-blob", "websockets", "orjson",
    "ujson", "pyparsing", "wrapt", "tenacity", "cachetools", "filelock", "tomli",
}

# npm package names (including common scoped ones).
NPM = {
    "react", "react-dom", "lodash", "axios", "express", "chalk", "commander",
    "debug", "moment", "dayjs", "uuid", "dotenv", "cors", "body-parser",
    "mongoose", "jsonwebtoken", "bcrypt", "bcryptjs", "passport", "ws",
    "socket.io", "webpack", "@babel/core", "typescript", "ts-node", "eslint",
    "prettier", "jest", "mocha", "chai", "vite", "vue", "next", "nuxt", "svelte",
    "tailwindcss", "postcss", "autoprefixer", "rxjs", "redux", "react-redux",
    "zustand", "immer", "classnames", "styled-components", "formik", "yup", "zod",
    "date-fns", "ramda", "underscore", "async", "bluebird", "node-fetch", "got",
    "request", "cheerio", "puppeteer", "playwright", "nodemon", "pm2", "winston",
    "morgan", "helmet", "multer", "sharp", "semver", "glob", "rimraf", "fs-extra",
    "minimist", "yargs", "inquirer", "ora", "cross-env", "concurrently", "husky",
    "lint-staged", "@types/node", "@types/react", "esbuild", "rollup", "babel-jest",
    "graphql", "apollo-server", "@apollo/client", "knex", "sequelize", "typeorm",
    "prisma", "@prisma/client", "ioredis", "node-cron", "nanoid", "pino", "joi",
}

# Go module paths. Compared on the full path AND on the trailing element.
GO = {
    "github.com/stretchr/testify", "github.com/gin-gonic/gin",
    "github.com/gorilla/mux", "github.com/spf13/cobra", "github.com/spf13/viper",
    "github.com/sirupsen/logrus", "go.uber.org/zap", "github.com/pkg/errors",
    "golang.org/x/sync", "golang.org/x/crypto", "golang.org/x/net",
    "github.com/google/uuid", "github.com/golang-jwt/jwt", "github.com/jmoiron/sqlx",
    "github.com/lib/pq", "github.com/go-sql-driver/mysql", "gorm.io/gorm",
    "github.com/redis/go-redis", "go.mongodb.org/mongo-driver",
    "github.com/prometheus/client_golang", "google.golang.org/grpc",
    "google.golang.org/protobuf", "github.com/aws/aws-sdk-go",
    "github.com/aws/aws-sdk-go-v2", "github.com/labstack/echo",
    "github.com/gofiber/fiber", "github.com/go-chi/chi",
    "github.com/julienschmidt/httprouter", "github.com/mattn/go-sqlite3",
    "github.com/joho/godotenv", "github.com/google/go-cmp",
    "github.com/hashicorp/go-multierror", "github.com/cenkalti/backoff",
    "github.com/stretchr/objx", "github.com/davecgh/go-spew",
}


def corpus_for(ecosystem: str) -> set[str]:
    return {"pypi": PYPI, "npm": NPM, "go": GO}.get(ecosystem, set())
