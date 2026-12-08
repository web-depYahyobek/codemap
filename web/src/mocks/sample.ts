// Small hand-written project built from the examples in docs/api-contract.md.
import type { MockProjectSpec } from "./dataset";

export const SAMPLE_PROJECT: MockProjectSpec = {
  id: 1,
  name: "python-app",
  root_path: "/home/me/code/python-app",
  created_at: "2026-12-07T20:00:00Z",
  last_scanned_at: "2026-12-07T21:03:11Z",
  files: [
    { path: "src/app/__init__.py", language: "python", lines: 3 },
    {
      path: "src/app/main.py",
      language: "python",
      lines: 120,
      hasMain: true,
      imports: [
        { module: "os", line: 1 },
        { module: "requests", line: 2 },
        { module: ".models", line: 3, names: ["User"], target: "src/app/models.py" },
        { module: ".users", line: 4, names: ["UserService"], target: "src/app/users.py" },
        { module: ".services.auth", line: 5, names: ["login"], target: "src/app/services/auth.py" },
        { module: ".api.routes", line: 6, names: ["router"], target: "src/app/api/routes.py" },
      ],
      symbols: [
        { qname: "create_app", kind: "function", start: 10, end: 60, signature: "def create_app(config: dict) -> App", calls: [{ target: "src/app/services/auth.py#login", line: 22 }, { target: "src/app/users.py#UserService.list", line: 30 }] },
        { qname: "main", kind: "function", start: 100, end: 118, signature: "def main() -> None", calls: [{ target: "src/app/main.py#create_app", line: 104 }] },
      ],
    },
    {
      path: "src/app/models.py",
      language: "python",
      lines: 140,
      imports: [
        { module: "sqlalchemy", line: 1, names: ["Column", "Integer"] },
        { module: ".db", line: 2, names: ["Base"], target: "src/app/db.py" },
      ],
      symbols: [
        { qname: "User", kind: "class", start: 5, end: 40, signature: "class User(Base):", bases: ["src/app/db.py#Base"] },
        { qname: "User.save", kind: "method", start: 14, end: 22, signature: "def save(self) -> None", calls: [{ target: "src/app/db.py#Session.commit", line: 20 }] },
        { qname: "User.delete", kind: "method", start: 24, end: 30, signature: "def delete(self) -> None" },
        { qname: "Invoice", kind: "class", start: 45, end: 90, signature: "class Invoice(Base):", bases: ["src/app/db.py#Base"] },
        { qname: "Invoice.total", kind: "method", start: 60, end: 72, signature: "def total(self) -> Decimal" },
      ],
    },
    {
      path: "src/app/users.py",
      language: "python",
      lines: 80,
      imports: [
        { module: ".models", line: 1, names: ["User"], target: "src/app/models.py" },
        { module: ".db", line: 2, names: ["Session"], target: "src/app/db.py" },
      ],
      symbols: [
        { qname: "UserService", kind: "class", start: 5, end: 70, signature: "class UserService:" },
        { qname: "UserService.list", kind: "method", start: 10, end: 25, signature: "def list(self) -> list[User]" },
        { qname: "UserService.create", kind: "method", start: 27, end: 50, signature: "def create(self, name: str) -> User", calls: [{ target: "src/app/models.py#User.save", line: 45 }] },
      ],
    },
    {
      path: "src/app/db.py",
      language: "python",
      lines: 60,
      imports: [
        { module: "sqlalchemy", line: 1, names: ["create_engine"] },
        { module: "config.settings", line: 2, names: ["DATABASE_URL"], target: "config/settings.py" },
      ],
      symbols: [
        { qname: "Base", kind: "class", start: 6, end: 10, signature: "class Base(DeclarativeBase):" },
        { qname: "Session", kind: "class", start: 12, end: 40, signature: "class Session:" },
        { qname: "Session.commit", kind: "method", start: 20, end: 30, signature: "def commit(self) -> None" },
      ],
    },
    {
      path: "src/app/big.py",
      language: "python",
      lines: 900,
      imports: [
        { module: ".models", line: 1, names: ["User", "Invoice"], target: "src/app/models.py" },
        { module: ".utils", line: 2, names: ["fmt"], target: "src/app/utils.py" },
      ],
      symbols: [
        { qname: "ReportBuilder", kind: "class", start: 10, end: 880, signature: "class ReportBuilder:" },
        { qname: "ReportBuilder.build", kind: "method", start: 20, end: 400, signature: "def build(self) -> str", calls: [{ target: "src/app/utils.py#fmt", line: 33 }, { target: "src/app/models.py#Invoice.total", line: 90 }] },
      ],
    },
    {
      path: "src/app/old.py",
      language: "python",
      lines: 45,
      imports: [{ module: ".models", line: 1, names: ["User"], target: "src/app/models.py" }],
      symbols: [{ qname: "legacy_export", kind: "function", start: 4, end: 40, signature: "def legacy_export() -> None" }],
    },
    {
      path: "src/app/utils.py",
      language: "python",
      lines: 50,
      imports: [{ module: "datetime", line: 1 }],
      symbols: [{ qname: "fmt", kind: "function", start: 4, end: 12, signature: "def fmt(value: object) -> str" }],
    },
    { path: "src/app/services/__init__.py", language: "python", lines: 1 },
    {
      path: "src/app/services/auth.py",
      language: "python",
      lines: 110,
      imports: [
        { module: "jwt", line: 1 },
        { module: "..models", line: 2, names: ["User"], target: "src/app/models.py" },
        { module: "..users", line: 3, names: ["UserService"], target: "src/app/users.py" },
        { module: "helpers", line: 4, names: ["hash_pw"], target: "src/app/utils.py", confidence: "heuristic" },
      ],
      symbols: [
        { qname: "login", kind: "function", start: 8, end: 40, signature: "def login(name: str, password: str) -> Token", calls: [{ target: "src/app/users.py#UserService.list", line: 15 }] },
        { qname: "Token", kind: "class", start: 50, end: 80, signature: "class Token:" },
      ],
    },
    {
      path: "src/app/services/billing.py",
      language: "python",
      lines: 130,
      imports: [
        { module: "stripe", line: 1 },
        { module: "..models", line: 2, names: ["Invoice"], target: "src/app/models.py" },
        { module: ".auth", line: 3, names: ["Token"], target: "src/app/services/auth.py" },
      ],
      symbols: [
        { qname: "charge", kind: "function", start: 6, end: 50, signature: "def charge(invoice: Invoice) -> bool", calls: [{ target: "src/app/models.py#Invoice.total", line: 12 }] },
      ],
    },
    {
      path: "src/app/api/routes.py",
      language: "python",
      lines: 95,
      imports: [
        { module: "fastapi", line: 1, names: ["APIRouter"] },
        { module: "..services.auth", line: 2, names: ["login"], target: "src/app/services/auth.py" },
        { module: "..services.billing", line: 3, names: ["charge"], target: "src/app/services/billing.py" },
        { module: "..models", line: 4, names: ["User"], target: "src/app/models.py" },
        { module: ".schemas", line: 5, names: ["UserOut"], target: "src/app/api/schemas.py" },
      ],
      symbols: [
        { qname: "get_user", kind: "function", start: 10, end: 20, signature: "def get_user(user_id: int) -> UserOut" },
        { qname: "pay", kind: "function", start: 22, end: 40, signature: "def pay(invoice_id: int) -> dict", calls: [{ target: "src/app/services/billing.py#charge", line: 30 }] },
      ],
    },
    {
      path: "src/app/api/schemas.py",
      language: "python",
      lines: 40,
      imports: [
        { module: "pydantic", line: 1, names: ["BaseModel"] },
        { module: "..models", line: 2, names: ["User"], target: "src/app/models.py" },
      ],
      symbols: [{ qname: "UserOut", kind: "class", start: 5, end: 15, signature: "class UserOut(BaseModel):" }],
    },
    {
      path: "src/a.py",
      language: "python",
      lines: 20,
      imports: [{ module: "b", line: 1, names: ["helper_b"], target: "src/b.py" }],
      symbols: [{ qname: "helper_a", kind: "function", start: 3, end: 10, signature: "def helper_a() -> int" }],
    },
    {
      path: "src/b.py",
      language: "python",
      lines: 22,
      imports: [{ module: "a", line: 1, names: ["helper_a"], target: "src/a.py" }],
      symbols: [{ qname: "helper_b", kind: "function", start: 3, end: 12, signature: "def helper_b() -> int" }],
    },
    {
      path: "src/cli.py",
      language: "python",
      lines: 30,
      imports: [
        { module: "argparse", line: 1 },
        { module: "a", line: 2, names: ["helper_a"], target: "src/a.py" },
        { module: "app.models", line: 3, names: ["User"], target: "src/app/models.py" },
      ],
      symbols: [{ qname: "run", kind: "function", start: 6, end: 28, signature: "def run(argv: list[str]) -> int" }],
    },
    {
      path: "config/settings.py",
      language: "python",
      lines: 30,
      imports: [{ module: "os", line: 1 }],
      secrets: [{ line: 12, kind: "aws_access_key" }],
    },
    {
      path: "tests/test_models.py",
      language: "python",
      lines: 60,
      imports: [
        { module: "pytest", line: 1 },
        { module: "src.app.models", line: 2, names: ["User"], target: "src/app/models.py" },
      ],
      symbols: [{ qname: "test_save", kind: "function", start: 5, end: 20, signature: "def test_save() -> None" }],
    },
    {
      path: "web/index.ts",
      language: "typescript",
      lines: 40,
      imports: [
        { module: "react", line: 1, names: ["createElement"] },
        { module: "./api", line: 2, names: ["fetchUsers"], target: "web/api.ts" },
      ],
      symbols: [{ qname: "start", kind: "function", start: 5, end: 30, signature: "function start(): void", calls: [{ target: "web/api.ts#fetchUsers", line: 12 }] }],
    },
    {
      path: "web/api.ts",
      language: "typescript",
      lines: 70,
      imports: [{ module: "./types", line: 1, names: ["User"], target: "web/types.ts", confidence: "heuristic" }],
      symbols: [{ qname: "fetchUsers", kind: "function", start: 4, end: 20, signature: "export async function fetchUsers(): Promise<User[]>" }],
    },
    {
      path: "web/types.ts",
      language: "typescript",
      lines: 25,
      symbols: [
        { qname: "User", kind: "interface", start: 1, end: 6, signature: "export interface User" },
        { qname: "Role", kind: "type", start: 8, end: 8, signature: "export type Role = \"admin\" | \"user\"" },
      ],
    },
    { path: "web/generated/schema.ts", language: "typescript", lines: 400, generated: true, imports: [{ module: "../types", line: 1, names: ["User"], target: "web/types.ts" }] },
    { path: "scripts/deploy.sh", language: "shell", lines: 35, status: "unsupported" },
    { path: "src/app/broken.py", language: "python", lines: 12, parseErrors: true },
  ],
};
