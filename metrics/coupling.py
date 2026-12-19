"""Métrica de acoplamento (Martin): Ca, Ce, I, A e D por componente.

Uso:
    python metrics/coupling.py <caminho de app/helpdesk> <nome>

Grava metrics/results/<nome>.csv (component,ca,ce,i,a,d) e metrics/results/<nome>.png
(gráfico A x I com a Main Sequence).

Régua (requisito 3 do desafio, fixa para todas as medições):
- componente: cada módulo .py do pacote, incluindo subpastas, exceto __init__.py,
  identificado pelo caminho com pontos relativo ao pacote (ex.: adapters.gateway);
- dependência: import relativo ou absoluto que resolve para OUTRO componente;
  bibliotecas externas e da biblioteca padrão não contam;
- Ca: quantos componentes importam este; Ce: quantos este importa;
- I = Ce / (Ce + Ca), ou 0 se ambos forem zero;
- A = classes abstratas (herdam de typing.Protocol ou abc.ABC) / total de classes,
  ou 0 sem classes;
- D = |A + I - 1|; valores arredondados para 2 casas.
"""
import ast
import csv
import sys
from pathlib import Path

ABSTRACT_BASES = {"Protocol", "ABC"}


def discover(root: Path) -> dict[str, Path]:
    """Mapeia nome com pontos -> arquivo, para todo .py exceto __init__.py."""
    components = {}
    for path in sorted(root.rglob("*.py")):
        if path.name == "__init__.py":
            continue
        rel = path.relative_to(root).with_suffix("")
        components[".".join(rel.parts)] = path
    return components


def _base_name(node: ast.expr) -> str | None:
    if isinstance(node, ast.Subscript):  # Protocol[T]
        node = node.value
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):  # typing.Protocol, abc.ABC
        return node.attr
    return None


def abstractness(tree: ast.Module) -> float:
    classes = [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]
    if not classes:
        return 0.0
    abstract = sum(1 for c in classes if any(_base_name(b) in ABSTRACT_BASES for b in c.bases))
    return abstract / len(classes)


def dependencies(name: str, tree: ast.Module, components: set[str], package: str) -> set[str]:
    """Componentes que `name` importa, resolvendo imports relativos e absolutos."""
    # Pacote do módulo, relativo à raiz medida ("" na raiz).
    own_package = name.split(".")[:-1]
    found: set[str] = set()

    def strip_root(dotted: str) -> str | None:
        """Converte um caminho absoluto (helpdesk.x.y) em caminho relativo à raiz (x.y)."""
        if dotted == package:
            return ""
        if dotted.startswith(package + "."):
            return dotted[len(package) + 1:]
        return None

    def add(candidate: str) -> bool:
        if candidate in components and candidate != name:
            found.add(candidate)
            return True
        return False

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                rel = strip_root(alias.name)
                if rel:
                    add(rel)
        elif isinstance(node, ast.ImportFrom):
            if node.level:  # relativo: sobe (level - 1) pacotes a partir do pacote do módulo
                up = node.level - 1
                if up > len(own_package):
                    continue
                parts = own_package[:len(own_package) - up] if up else list(own_package)
                if node.module:
                    parts = parts + node.module.split(".")
                base = ".".join(parts)
            else:
                rel = strip_root(node.module or "")
                if rel is None:
                    continue  # biblioteca externa ou padrão
                base = rel
            for alias in node.names:
                # `from pkg import modulo` resolve para o submódulo; senão, para o próprio módulo.
                sub = f"{base}.{alias.name}" if base else alias.name
                if not add(sub) and base:
                    add(base)
    return found


def measure(root: Path) -> list[dict]:
    root = root.resolve()
    package = root.name
    files = discover(root)
    names = set(files)
    trees = {n: ast.parse(p.read_text(encoding="utf-8"), filename=str(p)) for n, p in files.items()}
    efferent = {n: dependencies(n, trees[n], names, package) for n in names}
    afferent = {n: {m for m in names if n in efferent[m]} for n in names}

    rows = []
    for n in sorted(names):
        ca, ce = len(afferent[n]), len(efferent[n])
        i = ce / (ce + ca) if (ce + ca) else 0.0
        a = abstractness(trees[n])
        d = abs(a + i - 1)
        rows.append({"component": n, "ca": ca, "ce": ce,
                     "i": round(i, 2), "a": round(a, 2), "d": round(d, 2)})
    return rows


def write_csv(rows: list[dict], path: Path) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["component", "ca", "ce", "i", "a", "d"])
        for r in rows:
            w.writerow([r["component"], r["ca"], r["ce"], f"{r['i']:.2f}", f"{r['a']:.2f}", f"{r['d']:.2f}"])


def plot(rows: list[dict], name: str, path: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    ink, muted, mark = "#1f2328", "#6e7781", "#2a6fdb"
    fig, ax = plt.subplots(figsize=(8, 8), dpi=120)
    ax.fill([0, 0.5, 0], [0, 0, 0.5], color="#d1242f", alpha=0.08, linewidth=0)
    ax.fill([1, 0.5, 1], [1, 1, 0.5], color="#9a6700", alpha=0.08, linewidth=0)
    ax.text(0.02, 0.44, "zona de dor", color=muted, fontsize=9)
    ax.text(0.72, 1.02, "zona de inutilidade", color=muted, fontsize=9)
    ax.plot([0, 1], [1, 0], color=muted, linewidth=1.5, linestyle="--", label="Main Sequence (A + I = 1)")

    # Componentes no mesmo ponto recebem um rótulo só, com os nomes empilhados.
    points: dict[tuple, list[str]] = {}
    for r in rows:
        points.setdefault((r["i"], r["a"]), []).append(r["component"])
    for (i, a), comps in points.items():
        ax.scatter([i], [a], s=60, color=mark, edgecolor="white", linewidth=2, zorder=3)
        # Rótulo inclinado: evita colisão entre pontos com I próximos.
        ax.annotate(", ".join(comps), (i, a), textcoords="offset points", xytext=(4, 6),
                    fontsize=8, color=ink, va="bottom", ha="left", rotation=40,
                    rotation_mode="anchor")

    ax.set_xlim(-0.05, 1.25)
    ax.set_ylim(-0.05, 1.3)
    ax.set_xlabel("Instabilidade I = Ce / (Ca + Ce)", color=ink)
    ax.set_ylabel("Abstração A", color=ink)
    ax.set_title(f"A × I — {name}", color=ink, loc="left")
    ax.grid(color="#eaeef2", linewidth=0.8)
    for s in ax.spines.values():
        s.set_color("#d0d7de")
    ax.tick_params(colors=muted)
    ax.legend(loc="upper right", frameon=False, fontsize=9)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__)
        return 2
    root, name = Path(argv[1]), argv[2]
    if not root.is_dir():
        print(f"pasta não encontrada: {root}")
        return 2
    out = Path(__file__).parent / "results"
    out.mkdir(parents=True, exist_ok=True)
    rows = measure(root)
    write_csv(rows, out / f"{name}.csv")
    plot(rows, name, out / f"{name}.png")
    for r in rows:
        print(f"{r['component']:<24} ca={r['ca']} ce={r['ce']} i={r['i']:.2f} a={r['a']:.2f} d={r['d']:.2f}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
