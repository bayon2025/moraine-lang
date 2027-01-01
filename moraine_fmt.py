"""Syntax-aware Moraine formatter. Only whitespace changes; imports are not opened."""
import argparse
import moraine_frontends as frontends
import os
import secrets
import stat
import sys
from contextlib import ExitStack
from pathlib import Path

MAX_SOURCE = 1024 * 1024


def lexemes(source):
    from moraine import LEX, Error, Token
    pos = 0
    while pos < len(source):
        match = LEX.match(source, pos)
        if not match:
            raise Error(Token(source[pos], pos), "unexpected character")
        text = match[0]
        if not text.isspace():
            yield text, pos
        pos = match.end()


def format_source(source):
    from moraine import Parser

    syntax = Parser(source).file(syntax_only=True)
    unary = set()

    def collect(value):
        if isinstance(value, (tuple, list)):
            if len(value) == 3 and value[0] == "unary":
                unary.add(value[1].pos)
            for item in value:
                collect(item)
    collect(syntax)

    tokens = list(lexemes(source))
    generic_tight=set()
    # Parser already validated generic lists; preserve tight angle brackets
    # for declaration, explicit application and scalar outcome types.
    for i in range(2,len(tokens)):
        if tokens[i][0]!='<':continue
        is_decl=tokens[i-2][0]=='fn'
        is_call=tokens[i-2][0]==tokens[i-1][0]==':'
        is_result=tokens[i-1][0] in ('outcome','vec','option','box','priority')
        if not (is_decl or is_call or is_result):continue
        j=i+1;level=1
        while j<len(tokens) and tokens[j][0] not in ('{',';','('):
            if tokens[j][0]=='<':level+=1
            elif tokens[j][0]=='>':
                level-=1
                if level==0:break
            j+=1
        if j<len(tokens) and tokens[j][0]=='>' and level==0:
            generic_tight.update(tokens[k][1] for k in (i,i+1,j))
            if j+1<len(tokens) and tokens[j+1][0]=='(':generic_tight.add(tokens[j+1][1])
    for i in range(2,len(tokens)):
        if tokens[i-2][0]==tokens[i-1][0]==':':generic_tight.add(tokens[i][1])
    lines, braces = [], []
    depth = brackets = parens = 0
    line, previous, previous_pos = "", "", -1
    previous_end = 0
    pending = False
    struct_pending = False
    blank = False

    def flush():
        nonlocal line
        if line:
            lines.append(line)
            line = ""

    def add(text, space=False):
        nonlocal line
        if not line:
            line = " " * (depth * 4) + text
        else:
            line += (" " if space else "") + text

    def needs_space(text, position):
        if position in generic_tight:return False
        if not previous:
            return False
        if text in (")", "]", ",", ";", ":", "."):
            return False
        if previous in ("(", "[", ".") or previous_pos in unary:
            return False
        if text == "(":
            return previous in ("if", "while", "match", "return", "try", "defer", "=", "->", "+", "-", "*", "/", "%", "<", ">", "<=", ">=", "==", "!=", "&&", "||")
        if text == "[":
            return previous in ("borrow", "mut", ":", "->", "=", "return", ",", ";", "+", "-", "*", "/", "%", "<", ">", "<=", ">=", "==", "!=", "&&", "||")
        return True

    for text, pos in tokens:
        if text.startswith("//"):
            # Preserve a trailing comment on its statement, and standalone
            # comments on a separate line even when between expression tokens.
            trailing = "\n" not in source[previous_end:pos] and bool(line)
            if not trailing:
                flush()
            add(text, trailing)
            flush()
            pending = blank = False
            previous_end = pos + len(text)
            continue

        if text == "}":
            flush()
            depth -= 1
            braces.pop()
            add(text)
            pending = True
            blank = depth == 0
        else:
            if pending and text != "else":
                flush()
                if blank and lines and lines[-1]:
                    lines.append("")
            pending = blank = False
            if text in ("struct", "enum") and depth == 0:
                struct_pending = True
            if text == "{":
                add(text, bool(line))
                braces.append("struct" if struct_pending else "block")
                struct_pending = False
                depth += 1
                pending = True
            else:
                add(text, bool(line) and needs_space(text, pos))
                if text == "[":
                    brackets += 1
                elif text == "]":
                    brackets -= 1
                elif text == "(":
                    parens += 1
                elif text == ")":
                    parens -= 1
                elif text == ";" and brackets == 0:
                    pending = True
                elif text == "," and braces and braces[-1] == "struct" and brackets == parens == 0:
                    pending = True
        previous, previous_pos, previous_end = text, pos, pos + len(text)

    flush()
    output = "\n".join(lines)
    if output:
        output += "\n"
    # A formatter must never introduce a fused token, edit a literal/comment,
    # or emit invalid syntax. This assertion uses the compiler's actual lexer.
    if [t for t, _ in tokens] != [t for t, _ in lexemes(output)]:
        raise ValueError("formatter changed lexical tokens; original file preserved")
    Parser(output).file(syntax_only=True)
    return output


def format_document(path, source):
    if path.suffix == ".mor":
        return format_source(source)
    plugin = frontends.load(frontends.for_suffix(path.suffix))
    formatter = getattr(plugin, "format_source", None)
    if not callable(formatter):
        raise ValueError("frontend does not support formatting")
    result = formatter(source)
    if len(result.encode("utf-8")) > MAX_SOURCE:
        raise ValueError("formatted source exceeds formatter size limit")
    return result


def open_source(path, stack):
    """Descriptor-relative access denies symlinks in every supplied component."""
    absolute = path.absolute()
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open(absolute.anchor, flags)
    stack.callback(os.close, fd)
    for part in absolute.parts[1:-1]:
        fd = os.open(part, flags, dir_fd=fd)
        stack.callback(os.close, fd)
    if absolute.suffix != ".mor" and not frontends.for_suffix(absolute.suffix):
        raise ValueError("expected a .mor or registered frontend source file")
    file_fd = os.open(absolute.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
    with os.fdopen(file_fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode):
            raise ValueError("source must be a regular file")
        if info.st_size > MAX_SOURCE:
            raise ValueError("source exceeds formatter size limit")
        content = stream.read(MAX_SOURCE + 1)
        if len(content) > MAX_SOURCE:
            raise ValueError("source exceeds formatter size limit")
    return fd, absolute.name, info, content


def identity(info):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def unchanged(fd, name, info):
    current = os.stat(name, dir_fd=fd, follow_symlinks=False)
    if identity(current) != identity(info):
        raise ValueError("source changed during formatting; original file preserved")


def replace(fd, name, info, data):
    if info.st_nlink != 1:
        raise ValueError("refusing to replace a multiply linked source")
    unchanged(fd, name, info)
    temp = ".moraine-fmt-" + secrets.token_hex(12)
    try:
        temp_fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=fd)
        with os.fdopen(temp_fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fchmod(stream.fileno(), stat.S_IMODE(info.st_mode))
            os.fsync(stream.fileno())
        unchanged(fd, name, info)
        os.replace(temp, name, src_dir_fd=fd, dst_dir_fd=fd)
    finally:
        try:
            os.unlink(temp, dir_fd=fd)
        except FileNotFoundError:
            pass


def main(argv=None):
    from moraine import Error

    parser = argparse.ArgumentParser(prog="moraine fmt", description=__doc__)
    parser.add_argument("--check", action="store_true", help="check formatting without writing")
    parser.add_argument("sources", nargs="+", type=Path)
    args = parser.parse_args(argv)
    with ExitStack() as stack:
        changes = []
        seen = set()
        for path in args.sources:
            source = ""
            try:
                fd, name, info, raw = open_source(path, stack)
                key = (info.st_dev, info.st_ino)
                if key in seen:
                    continue
                seen.add(key)
                source = raw.decode("utf-8")
                formatted = format_document(path, source).encode("utf-8")
                if raw != formatted:
                    if not args.check and info.st_nlink != 1:
                        raise ValueError("refusing to replace a multiply linked source")
                    changes.append((path, fd, name, info, formatted))
            except Error as err:
                pos = err.token.pos
                line = source.count("\n", 0, pos) + 1
                col = pos - source.rfind("\n", 0, pos)
                excerpt = source.split("\n")[line - 1]
                print(f"{path}:{line}:{col}: error: {err.message}\n{excerpt}\n{' ' * (col - 1)}^", file=sys.stderr)
                return 1
            except (OSError, UnicodeError, ValueError, RecursionError) as err:
                print(f"{path}: error: {err}", file=sys.stderr)
                return 1
        if args.check:
            for path, *_ in changes:
                print(f"{path}: formatting required", file=sys.stderr)
            return int(bool(changes))
        # Validate every input before writing any. Each replacement is atomic.
        try:
            for _, fd, name, info, _ in changes:
                unchanged(fd, name, info)
            for _, fd, name, info, data in changes:
                replace(fd, name, info, data)
        except (OSError, ValueError) as err:
            print(f"moraine fmt: error: {err}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
