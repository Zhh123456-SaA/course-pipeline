"""Escape course material as data; render a small, explicit subset of TeX math."""
import re

_ESCAPES = {
    '\\': r'\textbackslash{}', '{': r'\{', '}': r'\}', '$': r'\$',
    '%': r'\%', '&': r'\&', '_': r'\_', '#': r'\#',
    '~': r'\textasciitilde{}', '^': r'\textasciicircum{}',
}
_SYMBOLS = dict(zip('αβγδθλμπρστφωΔΩΣΠ', (
    'alpha','beta','gamma','delta','theta','lambda','mu','pi','rho','sigma',
    'tau','phi','omega','Delta','Omega','Sigma','Pi')))
_SYMBOLS.update({'×':'times','→':'to','⇒':'Rightarrow','≤':'leq','≥':'geq',
                 '≠':'neq','≈':'approx','∞':'infty','∝':'propto','∂':'partial',
                 '∫':'int','∑':'sum','∈':'in','∇':'nabla','−':'mathord{-}',
                 '⊥':'perp','·':'cdot','±':'pm','⇌':'rightleftharpoons'})
_COMMANDS = set('frac dfrac tfrac sqrt vec hat bar overline underline text mathrm mathbf boldsymbol mathcal '
                'cdot cdots ldots dots sin cos tan ln log exp lim max min det left right lvert rvert '
                'lVert rVert approx equiv neq ne ge geq le leq pm mp div times int iint oint sum prod '
                'infty partial nabla alpha beta gamma delta epsilon varepsilon zeta eta theta iota kappa '
                'lambda mu nu xi pi rho sigma tau upsilon phi varphi chi psi omega Delta Gamma Theta '
                'Lambda Xi Pi Sigma Phi Psi Omega to rightarrow leftarrow Rightarrow Leftrightarrow '
                'rightarrow rightleftharpoons perp parallel propto in notin subset subseteq cup cap '
                'circ degree prime dot ddot mathord quad qquad'.split())
_PAIR = re.compile(r'(?<!\\)(?:\$\$(.+?)\$\$|\\\[(.+?)\\\]|\\\(([^\n]+?)\\\)|\$(?!\$)([^\n$]+?)\$(?!\$))', re.S)
_SCRIPT_DIGITS = str.maketrans('⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺⁽⁾₀₁₂₃₄₅₆₇₈₉₋₊₍₎',
                              '0123456789-+()0123456789-+()')
_SCRIPTS = re.compile(r'([⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺⁽⁾]+|[₀₁₂₃₄₅₆₇₈₉₋₊₍₎]+)')
_TOKEN = re.compile(r'\\(?:[A-Za-z]+|[, !;:{}|])|[{}]|[a-zA-Z0-9 +*/=<>()\[\]|,.;:!?\'^_\-\t\n]|[\u3400-\u9fff]')


def _prose(text):
    out = []
    for char in text:
        if char in _SYMBOLS:
            out.append(r'\ensuremath{' + '\\' + _SYMBOLS[char] + '}')
        elif char == '\n':
            out.append('\n\n')
        elif ord(char) >= 32 and not 0xe000 <= ord(char) <= 0xf8ff:
            out.append(_ESCAPES.get(char, char))
    return ''.join(out)


def _typeset_prose(text):
    parts = []
    for part in _SCRIPTS.split(text):
        if part and _SCRIPTS.fullmatch(part):
            fn = r'\textsuperscript' if part[0] in '⁰¹²³⁴⁵⁶⁷⁸⁹⁻⁺⁽⁾' else r'\textsubscript'
            parts.append(fn+'{'+part.translate(_SCRIPT_DIGITS)+'}')
        else:
            parts.append(_prose(part))
    return ''.join(parts)


def _math(body):
    body = ''.join(('\\'+_SYMBOLS[c]+' ') if c in _SYMBOLS else c for c in body)
    if '^^' in body or len(body)>1200:
        return None
    tokens = _TOKEN.findall(body)
    if ''.join(tokens) != body:
        return None
    depth = 0
    for t in tokens:
        if t.startswith('\\') and t[1:].isalpha() and t[1:] not in _COMMANDS:
            return None
        if t == '{':
            depth += 1
        elif t == '}':
            depth -= 1
        if not 0 <= depth <= 32:
            return None
    if depth or re.search(r'[_^]\s*(?:$|[_^}])',body):
        return None
    return body


def tex_text(value, *, plain=False):
    text = str(value or '').replace('\r\n','\n').replace('\r','\n')
    if plain:
        return _typeset_prose(text)
    parts, end = [], 0
    for match in _PAIR.finditer(text):
        parts.append(_typeset_prose(text[end:match.start()]))
        body = _math(next(v for v in match.groups() if v is not None).strip())
        parts.append(r'\('+body+r'\)' if body else _typeset_prose(match[0]))
        end = match.end()
    parts.append(_typeset_prose(text[end:]))
    return ''.join(parts)
