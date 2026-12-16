"""Git nos repositórios da base de conhecimento.

As pastas de quem usa nunca são alteradas, a não ser por um pull sem conflito e sem nada
pendente. O trabalho acontece em uma cópia ao lado (`git worktree`).
"""
from __future__ import annotations

import os
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

LINHAS_DO_DIFF = 600  # por arquivo, para a janela continuar leve
PROTEGIDAS = {"main", "master", "stg", "staging", "dev", "develop"}


class ErroGit(Exception):
    """Problema com mensagem pronta para o usuário."""


def _nome(args: tuple[str, ...]) -> str:
    return args[2] if args[0] == "-c" else args[0]


def git(pasta: Path, *args: str, tempo: int = 300) -> str:
    ambiente = os.environ | {"GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"}
    try:
        r = subprocess.run(["git", "-c", "core.longpaths=true", "-C", str(pasta), *args],
                           env=ambiente, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", stdin=subprocess.DEVNULL, timeout=tempo,
                           creationflags=subprocess.CREATE_NO_WINDOW)
    except FileNotFoundError:
        raise ErroGit("o git não está instalado") from None
    except subprocess.TimeoutExpired:
        raise ErroGit(f"git {_nome(args)} demorou demais em {pasta.name}") from None
    if r.returncode:
        detalhe = (r.stderr.strip() or r.stdout.strip())[-1500:]
        # O endereço do remoto pode trazer uma credencial
        detalhe = re.sub(r"//[^/@\s]+@", "//***@", detalhe)
        raise ErroGit(f"git {_nome(args)} em {pasta.name}: {detalhe}")
    return r.stdout.strip()


def _ok(pasta: Path, *args: str) -> bool:
    try:
        git(pasta, *args)
        return True
    except ErroGit:
        return False


@dataclass(frozen=True)
class Repositorio:
    pasta: Path

    @property
    def nome(self) -> str:
        return self.pasta.name

    def atualizar(self) -> str:
        """Busca as novidades, faz pull se for seguro e descreve como a pasta ficou."""
        aviso = ""
        try:
            git(self.pasta, "fetch", "--quiet", "origin", tempo=120)
        except ErroGit:
            aviso = ", não consegui buscar novidades"
        atual = git(self.pasta, "branch", "--show-current") or "sem branch"
        if git(self.pasta, "status", "--porcelain"):
            return f"{atual}, com alterações suas (não mexi){aviso}"
        if not _ok(self.pasta, "rev-parse", "@{u}"):
            return f"{atual}{aviso}"
        atras = int(git(self.pasta, "rev-list", "--count", "HEAD..@{u}"))
        if atras and _ok(self.pasta, "merge", "--ff-only", "--quiet", "@{u}"):
            return f"{atual}, pull de {atras} commit(s){aviso}"
        return f"{atual}, " + (f"{atras} commit(s) atrás" if atras else "em dia") + aviso

    def padrao(self) -> str:
        try:
            return git(self.pasta, "symbolic-ref", "--short",
                       "refs/remotes/origin/HEAD").removeprefix("origin/")
        except ErroGit:
            return next((b for b in ("main", "master") if self.existe(b)), "")

    def existe(self, branch: str) -> bool:
        """A branch existe no GitHub (pelo último fetch)?"""
        return _ok(self.pasta, "show-ref", "--verify", "--quiet", f"refs/remotes/origin/{branch}")

    def existe_aqui(self, branch: str) -> bool:
        return _ok(self.pasta, "show-ref", "--verify", "--quiet", f"refs/heads/{branch}")

    def nome_valido(self, branch: str) -> bool:
        return not branch.startswith("-") and _ok(self.pasta, "check-ref-format",
                                                  f"refs/heads/{branch}")

    def protegida(self, branch: str) -> bool:
        return branch.lower() in PROTEGIDAS or branch == self.padrao()

    def branches(self) -> list[str]:
        """Branches do GitHub, da mais recente para a mais antiga."""
        nomes = git(self.pasta, "for-each-ref", "--sort=-committerdate",
                    "--format=%(refname:lstrip=3)", "refs/remotes/origin").splitlines()
        return [n for n in nomes if n != "HEAD"]

    def pagina_do_pr(self, destino: str, branch: str) -> str:
        """Página do GitHub que abre o PR. Vazio se o remoto não for o GitHub."""
        remoto = git(self.pasta, "remote", "get-url", "origin")
        m = re.search(r"github\.com[:/]([\w.-]+/[\w.-]+?)(?:\.git)?/?$", remoto)
        return (f"https://github.com/{m[1]}/compare/{quote(destino)}...{quote(branch)}?expand=1"
                if m else "")


def listar(base: Path) -> list[Repositorio]:
    """Repositórios da pasta. Cópias de trabalho têm `.git` como arquivo e ficam de fora."""
    return [Repositorio(p) for p in sorted(base.iterdir())
            if (p / ".git").is_dir() and _ok(p, "remote", "get-url", "origin")]


def atualizar_todos(repos: list[Repositorio]) -> list[str]:
    with ThreadPoolExecutor(8) as executor:
        return list(executor.map(Repositorio.atualizar, repos))


def ler_diff(texto: str) -> list[dict]:
    arquivos: list[dict] = []
    no_corpo = False
    for linha in texto.split("\n"):
        if linha.startswith("diff --git "):
            arquivos.append({"nome": linha.rpartition(" b/")[2].strip('"'), "mais": 0, "menos": 0,
                             "linhas": [], "cortado": False})
            no_corpo = False
            continue
        if not arquivos:
            continue
        atual = arquivos[-1]
        if linha.startswith("@@"):
            no_corpo = True
        elif not no_corpo:
            if linha.startswith("Binary files"):
                atual["linhas"].append("Arquivo binário")
            continue
        elif linha.startswith("+"):
            atual["mais"] += 1
        elif linha.startswith("-"):
            atual["menos"] += 1
        if len(atual["linhas"]) < LINHAS_DO_DIFF:
            atual["linhas"].append(linha.rstrip("\r")[:400])
        else:
            atual["cortado"] = True
    return arquivos


@dataclass(frozen=True)
class Trabalho:
    """Cópia separada de um repositório, com a branch onde o Claude atua."""
    repo: Repositorio
    pasta: Path
    branch: str
    base: str

    @staticmethod
    def _pasta(repo: Repositorio, chave: str) -> Path:
        return repo.pasta.with_name(f"{repo.nome}-{chave}-ikhnaie")

    @classmethod
    def criar(cls, repo: Repositorio, chave: str, base: str, branch: str) -> Trabalho:
        pasta = cls._pasta(repo, chave)
        git(repo.pasta, "fetch", "--quiet", "origin", base, tempo=120)
        git(repo.pasta, "worktree", "add", "--quiet", "--no-track", "-b", branch, str(pasta),
            f"refs/remotes/origin/{base}")
        git(repo.pasta, "config", f"branch.{branch}.ikhnaieBase", base)
        return cls(repo, pasta, branch, base)

    @classmethod
    def guardado(cls, repo: Repositorio, chave: str) -> Trabalho | None:
        pasta = cls._pasta(repo, chave)
        if not (pasta / ".git").is_file():
            return None
        try:
            branch = git(pasta, "branch", "--show-current")
            return cls(repo, pasta, branch, git(pasta, "config", f"branch.{branch}.ikhnaieBase"))
        except ErroGit:
            return None

    @property
    def _origem(self) -> str:
        """Commit de onde o trabalho partiu, mesmo que a base tenha avançado depois."""
        return git(self.pasta, "merge-base", "HEAD", f"refs/remotes/origin/{self.base}")

    def resumo(self) -> str:
        """Arquivos alterados desde a base, com ou sem commit. Vazio = nada mudou."""
        git(self.pasta, "add", "--all")
        return git(self.pasta, "diff", "--cached", "--stat", self._origem)

    def diff(self) -> list[dict]:
        """Arquivos alterados desde a base, com as linhas de cada um."""
        git(self.pasta, "add", "--all")
        return ler_diff(git(self.pasta, "-c", "core.quotepath=off", "diff", "--cached",
                            "--no-color", "--no-ext-diff", self._origem))

    def enviar(self, mensagem: str) -> None:
        git(self.pasta, "add", "--all")
        if git(self.pasta, "diff", "--cached", "--name-only"):
            git(self.pasta, "commit", "--quiet", "-m", mensagem)
        git(self.pasta, "push", "--quiet", "origin", f"HEAD:refs/heads/{self.branch}")

    def mesclar(self, destino: str) -> None:
        """Junta o trabalho em `destino` e envia. Se não existir, ela nasce da base."""
        if self.repo.protegida(destino):
            raise ErroGit(f"{destino} só recebe mudanças por PR")
        git(self.pasta, "fetch", "--quiet", "origin", tempo=120)
        partida = destino if self.repo.existe(destino) else self.base
        copia = self.pasta.with_name(self.pasta.name + "-merge")
        git(self.repo.pasta, "worktree", "add", "--quiet", "--detach", str(copia),
            f"refs/remotes/origin/{partida}")
        try:
            try:
                git(copia, "merge", "--no-ff", "--no-edit", "-m",
                    f"Merge branch '{self.branch}' into {destino}", self.branch)
            except ErroGit:
                conflitos = git(copia, "diff", "--name-only", "--diff-filter=U")
                if not conflitos:
                    raise
                raise ErroGit(f"o merge em {destino} tem conflito em: "
                              + ", ".join(conflitos.splitlines())) from None
            git(copia, "push", "--quiet", "origin", f"HEAD:refs/heads/{destino}")
        finally:
            _ok(self.repo.pasta, "worktree", "remove", "--force", str(copia))

    def remover(self, com_branch: bool = False) -> None:
        git(self.repo.pasta, "worktree", "remove", "--force", str(self.pasta))
        if com_branch:
            git(self.repo.pasta, "branch", "--quiet", "-D", self.branch)
