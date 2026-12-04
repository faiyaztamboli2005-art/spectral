# SPDX-License-Identifier: GPL-3.0-or-later
"""Whitelist transpiler: a strict Python subset -> C++17, with differential testing support.

Supported (v2)
  parameters   float, bool, and fixed-size float arrays written as the string annotation "float[64]" (read-only)
  statements   `x = expr` (first assignment at function top level), `x += / -= / *= expr`,
               `for i in range(K):` (K an int literal), `if cond: ... else: ...`, and one final `return expr`
  expressions  float/bool/small-int literals, locals, + - *, unary -, not, and/or on bools, comparisons (chains ok),
               abs(), `a if c else b`, and array reads a[i], a[i+c], a[i-c], a[c] whose bounds are checked statically.
Rejected on purpose: division, modulo, power, while, break/continue, early return, calls other than abs, attributes,
strings, integers as values, writing to arrays. Python and C++ disagree on those semantics (division by zero raises in
Python and gives inf in C++; Python ints never overflow), so equivalence could not be guaranteed.
"""
import ast
import ctypes
import hashlib
import inspect
import os
import re
import subprocess
import tempfile
import textwrap

CXXFLAGS = ["-std=c++17", "-O2", "-ffp-contract=off", "-fno-fast-math", "-shared", "-fPIC"]
_SAFE_INT, _MAX_N = 2 ** 53, 4096
_CPP_T = {"float": "double", "bool": "bool"}
_CT = {"float": ctypes.c_double, "bool": ctypes.c_bool}
_CMP = {ast.Lt: "<", ast.LtE: "<=", ast.Gt: ">", ast.GtE: ">=", ast.Eq: "==", ast.NotEq: "!="}
_ARITH = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*"}
_RESERVED = set("""alignas alignof and asm auto bitand bitor bool break case catch char class compl concept const consteval
constexpr const_cast continue decltype default delete do double dynamic_cast else enum explicit export extern false float for
friend goto if inline int long mutable namespace new noexcept not nullptr operator or private protected public register
reinterpret_cast requires return short signed sizeof static static_assert static_cast struct switch template this thread_local
throw true try typedef typeid typename union unsigned using virtual void volatile wchar_t while xor std""".split())


class TranspileError(Exception):
    """Raised when source falls outside the supported subset."""


def _err(node, msg):
    raise TranspileError(f"line {getattr(node, 'lineno', '?')}, col {getattr(node, 'col_offset', '?')}: {msg}")


def _name(node, n):
    if n in _RESERVED or n.startswith("_"):
        _err(node, f"name '{n}' is reserved or unsafe in C++")
    return n


class _Ctx:
    def __init__(self):
        self.vars, self.arrays, self.loops = {}, {}, {}   # name->type, name->length, name->(lo, hi)


def _index(node, ctx, n, arr):
    """Statically bounded index: constant, loop var, or loop var +/- constant."""
    if isinstance(node, ast.Constant) and isinstance(node.value, int) and not isinstance(node.value, bool):
        lo = hi = node.value; code = str(node.value)
    elif isinstance(node, ast.Name) and node.id in ctx.loops:
        (lo, hi), code = ctx.loops[node.id], node.id
    elif (isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub)) and isinstance(node.left, ast.Name)
          and node.left.id in ctx.loops and isinstance(node.right, ast.Constant) and isinstance(node.right.value, int)
          and not isinstance(node.right.value, bool)):
        c = node.right.value if isinstance(node.op, ast.Add) else -node.right.value
        (lo, hi), code = ctx.loops[node.left.id], f"{node.left.id} {'+' if c >= 0 else '-'} {abs(c)}"
        lo, hi = lo + c, hi + c
    else:
        _err(node, "array index must be a constant, a loop variable, or loop variable +/- constant")
    if lo < 0 or hi > n - 1:
        _err(node, f"index range [{lo}, {hi}] may leave array '{arr}' of length {n}")
    return code


def _expr(node, ctx):
    if isinstance(node, ast.Constant):
        v = node.value
        if isinstance(v, bool):
            return ("true" if v else "false"), "bool"
        if isinstance(v, float):
            if v != v or v in (float("inf"), float("-inf")):
                _err(node, "nan/inf literals are not supported")
            return repr(v), "float"
        if isinstance(v, int):
            if abs(v) > _SAFE_INT:
                _err(node, "integer literal too large to convert to double exactly")
            return repr(float(v)), "float"
        _err(node, f"unsupported constant {type(v).__name__}")
    if isinstance(node, ast.Name):
        if node.id in ctx.loops:
            _err(node, "a loop variable may only be used as an array index")
        if node.id in ctx.arrays:
            _err(node, f"array '{node.id}' must be indexed")
        if node.id not in ctx.vars:
            _err(node, f"unknown name '{node.id}'")
        return node.id, ctx.vars[node.id]
    if isinstance(node, ast.Subscript):
        if not (isinstance(node.value, ast.Name) and node.value.id in ctx.arrays):
            _err(node, "only float-array parameters can be indexed")
        arr = node.value.id
        return f"{arr}[{_index(node.slice, ctx, ctx.arrays[arr], arr)}]", "float"
    if isinstance(node, ast.UnaryOp):
        c, t = _expr(node.operand, ctx)
        if isinstance(node.op, (ast.USub, ast.UAdd)) and t == "float":
            return f"({'-' if isinstance(node.op, ast.USub) else '+'}{c})", "float"
        if isinstance(node.op, ast.Not) and t == "bool":
            return f"(!{c})", "bool"
        _err(node, f"unsupported unary operator {type(node.op).__name__} on {t}")
    if isinstance(node, ast.BinOp):
        if type(node.op) not in _ARITH:
            _err(node, f"operator {type(node.op).__name__} is not supported (only + - *)")
        (a, ta), (b, tb) = _expr(node.left, ctx), _expr(node.right, ctx)
        if ta != "float" or tb != "float":
            _err(node, "arithmetic requires float operands")
        return f"({a} {_ARITH[type(node.op)]} {b})", "float"
    if isinstance(node, ast.BoolOp):
        parts = [_expr(v, ctx) for v in node.values]
        if any(t != "bool" for _, t in parts):
            _err(node, "'and'/'or' require bool operands (Python returns operands, C++ returns bool)")
        return "(" + (" && " if isinstance(node.op, ast.And) else " || ").join(c for c, _ in parts) + ")", "bool"
    if isinstance(node, ast.IfExp):
        (c, tc), (a, ta), (b, tb) = _expr(node.test, ctx), _expr(node.body, ctx), _expr(node.orelse, ctx)
        if tc != "bool" or ta != tb:
            _err(node, "conditional expression needs a bool test and two branches of the same type")
        return f"({c} ? {a} : {b})", ta
    if isinstance(node, ast.Compare):
        operands = [_expr(node.left, ctx)] + [_expr(c, ctx) for c in node.comparators]
        types = {t for _, t in operands}
        if len(types) != 1:
            _err(node, "comparison between different types")
        out = []
        for i, op in enumerate(node.ops):
            if type(op) not in _CMP:
                _err(node, f"comparison {type(op).__name__} is not supported")
            if types == {"bool"} and type(op) not in (ast.Eq, ast.NotEq):
                _err(node, "bools may only be compared with == or !=")
            out.append(f"({operands[i][0]} {_CMP[type(op)]} {operands[i + 1][0]})")
        return "(" + " && ".join(out) + ")", "bool"
    if isinstance(node, ast.Call):
        if isinstance(node.func, ast.Name) and node.func.id == "abs" and len(node.args) == 1 and not node.keywords:
            c, t = _expr(node.args[0], ctx)
            if t != "float":
                _err(node, "abs() requires a float")
            return f"std::fabs({c})", "float"
        _err(node, "function calls are not supported (only abs)")
    _err(node, f"unsupported syntax: {type(node).__name__}")


def _stmts(body, ctx, depth, out, ind):
    pad = "    " * ind
    for s in body:
        if isinstance(s, ast.Assign):
            if len(s.targets) != 1 or not isinstance(s.targets[0], ast.Name):
                _err(s, "only simple 'name = expression' assignments are supported")
            n = _name(s, s.targets[0].id)
            if n in ctx.arrays or n in ctx.loops or n in getattr(ctx, "params", ()):
                _err(s, f"cannot assign to '{n}'")
            code, t = _expr(s.value, ctx)
            if n not in ctx.vars:
                if depth:
                    _err(s, f"first assignment of '{n}' must be at the top level of the function")
                ctx.vars[n] = t
                out.append(f"{pad}{_CPP_T[t]} {n} = {code};")
            else:
                if ctx.vars[n] != t:
                    _err(s, f"'{n}' changes type from {ctx.vars[n]} to {t}")
                out.append(f"{pad}{n} = {code};")
        elif isinstance(s, ast.AugAssign):
            if not (isinstance(s.target, ast.Name) and s.target.id in ctx.vars and type(s.op) in _ARITH):
                _err(s, "augmented assignment must be += -= or *= on an existing float variable")
            code, t = _expr(s.value, ctx)
            if ctx.vars[s.target.id] != "float" or t != "float":
                _err(s, "augmented assignment requires floats")
            out.append(f"{pad}{s.target.id} {_ARITH[type(s.op)]}= {code};")
        elif isinstance(s, ast.For):
            it = s.iter
            if s.orelse or not isinstance(s.target, ast.Name) or not (isinstance(it, ast.Call) and isinstance(it.func, ast.Name)
               and it.func.id == "range" and len(it.args) == 1 and isinstance(it.args[0], ast.Constant)
               and isinstance(it.args[0].value, int) and not isinstance(it.args[0].value, bool) and 1 <= it.args[0].value <= _MAX_N):
                _err(s, f"only 'for i in range(K)' with an integer literal 1 <= K <= {_MAX_N} is supported")
            i, k = _name(s, s.target.id), it.args[0].value
            if i in ctx.vars or i in ctx.arrays or i in ctx.loops:
                _err(s, f"loop variable '{i}' clashes with another name")
            ctx.loops[i] = (0, k - 1)
            out.append(f"{pad}for (int {i} = 0; {i} < {k}; ++{i}) {{")
            _stmts(s.body, ctx, depth + 1, out, ind + 1)
            out.append(f"{pad}}}")
            del ctx.loops[i]
        elif isinstance(s, ast.If):
            c, t = _expr(s.test, ctx)
            if t != "bool":
                _err(s, "if condition must be a bool")
            out.append(f"{pad}if ({c}) {{")
            _stmts(s.body, ctx, depth + 1, out, ind + 1)
            if s.orelse:
                out.append(f"{pad}}} else {{")
                _stmts(s.orelse, ctx, depth + 1, out, ind + 1)
            out.append(f"{pad}}}")
        else:
            _err(s, f"statement {type(s).__name__} is not supported")


def transpile_source(src):
    """Return (cpp_source, name, [param specs], return_type). A param spec is 'float', 'bool' or ('array', N)."""
    tree = ast.parse(textwrap.dedent(src))
    if len(tree.body) != 1 or not isinstance(tree.body[0], ast.FunctionDef):
        _err(tree, "source must contain exactly one top-level function")
    fn = tree.body[0]
    if fn.decorator_list:
        _err(fn, "decorators are not supported")
    a = fn.args
    if a.vararg or a.kwarg or a.kwonlyargs or a.defaults or a.kw_defaults or a.posonlyargs:
        _err(fn, "only plain positional parameters without defaults are supported")
    ctx, specs, cparams = _Ctx(), [], []
    ctx.params = set()
    for arg in a.args:
        n, ann = _name(arg, arg.arg), arg.annotation
        ctx.params.add(n)
        if isinstance(ann, ast.Name) and ann.id in _CPP_T:
            ctx.vars[n] = ann.id; specs.append(ann.id); cparams.append(f"{_CPP_T[ann.id]} {n}")
        elif isinstance(ann, ast.Constant) and isinstance(ann.value, str) and re.fullmatch(r"float\[\d+\]", ann.value):
            k = int(ann.value[6:-1])
            if not 1 <= k <= _MAX_N:
                _err(arg, f"array length must be between 1 and {_MAX_N}")
            ctx.arrays[n] = k; specs.append(("array", k)); cparams.append(f"const double* {n}")
        else:
            _err(arg, 'every parameter must be annotated float, bool, or a string like "float[64]"')
    if not (isinstance(fn.returns, ast.Name) and fn.returns.id in _CPP_T):
        _err(fn, "return type must be annotated float or bool")
    body = fn.body
    if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant) and isinstance(body[0].value.value, str):
        body = body[1:]
    if not body or not isinstance(body[-1], ast.Return) or body[-1].value is None:
        _err(fn, "the function must end with a single 'return <expression>'")
    out = []
    _stmts(body[:-1], ctx, 0, out, 1)
    code, t = _expr(body[-1].value, ctx)
    if t != fn.returns.id:
        _err(body[-1], f"expression has type {t} but function is declared to return {fn.returns.id}")
    name = _name(fn, fn.name)
    out.append(f"    return {code};")
    cpp = ("// Generated by Spectral. Do not edit.\n#include <cmath>\n"
           f'extern "C" {_CPP_T[t]} {name}({", ".join(cparams)}) {{\n' + "\n".join(out) + "\n}\n")
    return cpp, name, specs, t


def transpile(func):
    return transpile_source(inspect.getsource(func))[0]


class CompiledFn:
    """ctypes wrapper that accepts the same arguments as the Python original (lists or numpy arrays for arrays)."""

    def __init__(self, cfn, name, specs, rtype, path, cpp):
        self.cfn, self.name, self.specs, self.rtype, self.path, self.cpp = cfn, name, specs, rtype, path, cpp
        cfn.argtypes = [ctypes.POINTER(ctypes.c_double) if isinstance(s, tuple) else _CT[s] for s in specs]
        cfn.restype = _CT[rtype]

    @property
    def address(self):
        return ctypes.cast(self.cfn, ctypes.c_void_p).value

    def __call__(self, *args):
        conv = []
        for s, v in zip(self.specs, args):
            if isinstance(s, tuple):
                if len(v) != s[1]:
                    raise ValueError(f"expected an array of length {s[1]}, got {len(v)}")
                conv.append((ctypes.c_double * s[1])(*[float(x) for x in v]))
            else:
                conv.append(v)
        return self.cfn(*conv)


def build_shared(func, outdir=None):
    cpp, name, specs, rtype = transpile_source(inspect.getsource(func))
    outdir = outdir or tempfile.mkdtemp(prefix="spectral_")
    tag = hashlib.sha1(cpp.encode()).hexdigest()[:10]
    src, lib = os.path.join(outdir, f"{name}_{tag}.cpp"), os.path.join(outdir, f"{name}_{tag}.so")
    with open(src, "w") as f:
        f.write(cpp)
    subprocess.run(["g++", *CXXFLAGS, "-o", lib, src], check=True)
    return CompiledFn(getattr(ctypes.CDLL(lib), name), name, specs, rtype, lib, cpp)
