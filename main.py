import re
import uuid
import time
from typing import List, Dict, Any, Optional
from fastapi import FastAPI
from pydantic import BaseModel
from fastapi.middleware.cors import CORSMiddleware
from collections import deque

app = FastAPI(
    title="CompilEX Ultra Edition v6.0",
    description="Industrial Grade Compiler Pipeline — Extended"
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# In-memory compilation history (last 20)
compilation_history: deque = deque(maxlen=20)


# ==========================================
# 1. ADVANCED ERROR HANDLING
# ==========================================
class CompilerError(Exception):
    def __init__(self, stage: str, message: str, line: int = 0, column: int = 0):
        self.stage = stage
        self.message = message
        self.line = line
        self.column = column
        super().__init__(f"[{stage}] Line {line}:{column} - {message}")


# ==========================================
# 2. HIERARCHICAL AST SYSTEM
# ==========================================
class ASTNode:
    def __init__(
        self,
        kind: str,
        value: Any = None,
        children: Optional[List["ASTNode"]] = None,
        line: int = 0,
    ):
        self.kind = kind
        self.value = value
        self.children: List["ASTNode"] = children if children is not None else []
        self.line = line
        self.node_id = f"{kind}_{uuid.uuid4().hex[:6]}"

    def to_dict(self) -> Dict[str, Any]:
        label = f"{self.kind} ({self.value})" if self.value is not None else self.kind
        result: Dict[str, Any] = {"name": label, "id": self.node_id, "kind": self.kind}
        if self.value is not None:
            result["value"] = self.value
        result["line"] = self.line
        if self.children:
            result["children"] = [c.to_dict() for c in self.children]
        return result

    def to_text_tree(self, prefix: str = "", is_last: bool = True) -> str:
        """Generate a unicode text-tree representation."""
        connector = "└── " if is_last else "├── "
        label = f"{self.kind}: {self.value}" if self.value is not None else self.kind
        line = prefix + connector + label + "\n"
        child_prefix = prefix + ("    " if is_last else "│   ")
        for i, child in enumerate(self.children):
            line += child.to_text_tree(child_prefix, i == len(self.children) - 1)
        return line

    def to_flat_tree(self) -> List[Dict[str, Any]]:
        """Generate a flat list of nodes with depth info for frontend tree rendering."""
        nodes: List[Dict[str, Any]] = []
        self._flatten(nodes, 0)
        return nodes

    def _flatten(self, nodes: List[Dict[str, Any]], depth: int) -> None:
        label = f"{self.kind}: {self.value}" if self.value is not None else self.kind
        nodes.append({
            "id": self.node_id,
            "label": label,
            "kind": self.kind,
            "depth": depth,
            "childCount": len(self.children),
        })
        for child in self.children:
            child._flatten(nodes, depth + 1)

    def count_nodes(self) -> int:
        """Count total nodes in the subtree."""
        return 1 + sum(c.count_nodes() for c in self.children)

    def max_depth(self) -> int:
        """Get the maximum depth of the subtree."""
        if not self.children:
            return 1
        return 1 + max(c.max_depth() for c in self.children)


# ==========================================
# 3. LEXICAL ANALYZER (Stateful Tokenizer)
# ==========================================
KEYWORDS = {"if", "else", "while", "for", "print", "func", "return"}

class Lexer:
    TOKEN_SPEC = [
        ("COMMENT",   r"//[^\n]*"),
        ("STRING",    r'"[^"]*"'),
        ("NUMBER",    r"\d+(\.\d*)?"),
        ("ID",        r"[a-zA-Z_]\w*"),
        ("AND",       r"&&"),
        ("OR",        r"\|\|"),
        ("LTEQ",      r"<="),
        ("GTEQ",      r">="),
        ("EQEQ",      r"=="),
        ("NEQ",       r"!="),
        ("ASSIGN",    r"="),
        ("PLUS",      r"\+"),
        ("MINUS",     r"-"),
        ("MUL",       r"\*"),
        ("DIV",       r"/"),
        ("MOD",       r"%"),
        ("NOT",       r"!"),
        ("LPAREN",    r"\("),
        ("RPAREN",    r"\)"),
        ("LBRACE",    r"\{"),
        ("RBRACE",    r"\}"),
        ("LT",        r"<"),
        ("GT",        r">"),
        ("SEMICOLON", r";"),
        ("COMMA",     r","),
        ("NEWLINE",   r"\n"),
        ("SKIP",      r"[ \t]+"),
        ("ERROR",     r"."),
    ]

    def __init__(self, code: str):
        self.code = code
        self.tokens: List[Dict[str, Any]] = []

    def tokenize(self) -> List[Dict[str, Any]]:
        regex = "|".join(f"(?P<{name}>{pattern})" for name, pattern in self.TOKEN_SPEC)
        line_start = 0
        line_num = 1

        for mo in re.finditer(regex, self.code):
            kind = mo.lastgroup
            value = mo.group()
            column = mo.start() - line_start + 1

            if kind == "NEWLINE":
                line_start = mo.end()
                line_num += 1
            elif kind in ("SKIP", "COMMENT"):
                continue
            elif kind == "ERROR":
                raise CompilerError("Lexical", f"Illegal character '{value}'", line_num, column)
            else:
                # Keyword detection
                if kind == "ID" and value in KEYWORDS:
                    kind = value.upper()  # IF, ELSE, WHILE, FOR, PRINT, FUNC, RETURN
                self.tokens.append({
                    "type": kind,
                    "value": value,
                    "line": line_num,
                    "column": column,
                    "category": self._categorize(kind, value),
                })

        return self.tokens

    @staticmethod
    def _categorize(kind: str, value: str) -> str:
        """Categorize a token for frontend color-coding."""
        if kind in ("IF", "ELSE", "WHILE", "FOR", "PRINT", "FUNC", "RETURN"):
            return "keyword"
        if kind == "NUMBER":
            return "literal"
        if kind == "STRING":
            return "string"
        if kind == "ID":
            return "identifier"
        if kind in ("PLUS", "MINUS", "MUL", "DIV", "MOD", "ASSIGN",
                     "EQEQ", "NEQ", "LT", "GT", "LTEQ", "GTEQ",
                     "AND", "OR", "NOT"):
            return "operator"
        if kind in ("LPAREN", "RPAREN", "LBRACE", "RBRACE", "SEMICOLON", "COMMA"):
            return "punctuation"
        return "other"


# ==========================================
# 4. LL(1) RECURSIVE DESCENT PARSER
# ==========================================
class Parser:
    def __init__(self, tokens: List[Dict[str, Any]]):
        self.tokens = tokens
        self.pos = 0

    def peek(self) -> Optional[Dict[str, Any]]:
        if self.pos < len(self.tokens):
            return self.tokens[self.pos]
        return None

    def peek_type(self) -> Optional[str]:
        tok = self.peek()
        if tok is not None:
            return str(tok["type"])
        return None

    def consume(self, expected_type: Optional[str] = None) -> Dict[str, Any]:
        token = self.peek()
        if token is None:
            raise CompilerError("Syntax", "Unexpected End of File", 0, 0)
        if expected_type is not None and token["type"] != expected_type:
            raise CompilerError(
                "Syntax",
                f"Expected {expected_type} but found {token['type']} ('{token['value']}')",
                int(token["line"]),
                int(token["column"]),
            )
        self.pos += 1
        return token

    # ---- Grammar Rules ----

    def parse_program(self) -> ASTNode:
        statements: List[ASTNode] = []
        while self.peek() is not None:
            statements.append(self.parse_statement())
        return ASTNode("Program", children=statements)

    def parse_statement(self) -> ASTNode:
        ptype = self.peek_type()
        if ptype == "IF":
            return self.parse_if()
        if ptype == "WHILE":
            return self.parse_while()
        if ptype == "FOR":
            return self.parse_for()
        if ptype == "PRINT":
            return self.parse_print()
        if ptype == "FUNC":
            return self.parse_func_decl()
        if ptype == "RETURN":
            return self.parse_return()
        if ptype == "ID":
            # Look ahead: could be assignment or function call
            if self.pos + 1 < len(self.tokens) and self.tokens[self.pos + 1]["type"] == "LPAREN":
                return self.parse_func_call_stmt()
            return self.parse_assignment()
        if ptype == "LBRACE":
            return self.parse_block()
        tok = self.peek()
        if tok is not None:
            raise CompilerError(
                "Syntax",
                f"Unexpected token '{tok['value']}'",
                int(tok["line"]),
                int(tok["column"]),
            )
        raise CompilerError("Syntax", "Unexpected End of File", 0, 0)

    def parse_assignment(self) -> ASTNode:
        target = self.consume("ID")
        self.consume("ASSIGN")
        expr = self.parse_expr()
        if self.peek_type() == "SEMICOLON":
            self.consume("SEMICOLON")
        return ASTNode(
            "Assignment",
            value=target["value"],
            children=[expr],
            line=int(target["line"]),
        )

    def parse_if(self) -> ASTNode:
        tok = self.consume("IF")
        self.consume("LPAREN")
        condition = self.parse_logical_or()
        self.consume("RPAREN")
        then_body = self.parse_block_or_statement()
        children = [condition, then_body]
        if self.peek_type() == "ELSE":
            self.consume("ELSE")
            else_body = self.parse_block_or_statement()
            children.append(else_body)
        return ASTNode("IfStatement", children=children, line=int(tok["line"]))

    def parse_while(self) -> ASTNode:
        tok = self.consume("WHILE")
        self.consume("LPAREN")
        condition = self.parse_logical_or()
        self.consume("RPAREN")
        body = self.parse_block_or_statement()
        return ASTNode("WhileLoop", children=[condition, body], line=int(tok["line"]))

    def parse_for(self) -> ASTNode:
        tok = self.consume("FOR")
        self.consume("LPAREN")
        # init
        init = self.parse_assignment()
        # condition (after semicolon already consumed by parse_assignment or explicit)
        condition = self.parse_logical_or()
        if self.peek_type() == "SEMICOLON":
            self.consume("SEMICOLON")
        # update
        update = self.parse_assignment()
        self.consume("RPAREN")
        body = self.parse_block_or_statement()
        return ASTNode("ForLoop", children=[init, condition, update, body], line=int(tok["line"]))

    def parse_func_decl(self) -> ASTNode:
        tok = self.consume("FUNC")
        name = self.consume("ID")
        self.consume("LPAREN")
        params: List[ASTNode] = []
        if self.peek_type() != "RPAREN":
            p = self.consume("ID")
            params.append(ASTNode("Param", value=p["value"], line=int(p["line"])))
            while self.peek_type() == "COMMA":
                self.consume("COMMA")
                p = self.consume("ID")
                params.append(ASTNode("Param", value=p["value"], line=int(p["line"])))
        self.consume("RPAREN")
        body = self.parse_block()
        children = params + [body]
        return ASTNode("FuncDecl", value=name["value"], children=children, line=int(tok["line"]))

    def parse_func_call_stmt(self) -> ASTNode:
        node = self.parse_func_call_expr()
        if self.peek_type() == "SEMICOLON":
            self.consume("SEMICOLON")
        return node

    def parse_func_call_expr(self) -> ASTNode:
        name = self.consume("ID")
        self.consume("LPAREN")
        args: List[ASTNode] = []
        if self.peek_type() != "RPAREN":
            args.append(self.parse_expr())
            while self.peek_type() == "COMMA":
                self.consume("COMMA")
                args.append(self.parse_expr())
        self.consume("RPAREN")
        return ASTNode("FuncCall", value=name["value"], children=args, line=int(name["line"]))

    def parse_return(self) -> ASTNode:
        tok = self.consume("RETURN")
        expr = self.parse_expr()
        if self.peek_type() == "SEMICOLON":
            self.consume("SEMICOLON")
        return ASTNode("ReturnStmt", children=[expr], line=int(tok["line"]))

    def parse_print(self) -> ASTNode:
        tok = self.consume("PRINT")
        self.consume("LPAREN")
        expr = self.parse_expr()
        self.consume("RPAREN")
        if self.peek_type() == "SEMICOLON":
            self.consume("SEMICOLON")
        return ASTNode("PrintCall", children=[expr], line=int(tok["line"]))

    def parse_block_or_statement(self) -> ASTNode:
        if self.peek_type() == "LBRACE":
            return self.parse_block()
        return self.parse_statement()

    def parse_block(self) -> ASTNode:
        self.consume("LBRACE")
        stmts: List[ASTNode] = []
        while self.peek_type() is not None and self.peek_type() != "RBRACE":
            stmts.append(self.parse_statement())
        self.consume("RBRACE")
        return ASTNode("Block", children=stmts)

    # ---- Logical operators (lowest precedence) ----

    def parse_logical_or(self) -> ASTNode:
        node = self.parse_logical_and()
        while self.peek_type() == "OR":
            op = self.consume()
            right = self.parse_logical_and()
            node = ASTNode("LogicalOp", value="||", children=[node, right], line=int(op["line"]))
        return node

    def parse_logical_and(self) -> ASTNode:
        node = self.parse_logical_not()
        while self.peek_type() == "AND":
            op = self.consume()
            right = self.parse_logical_not()
            node = ASTNode("LogicalOp", value="&&", children=[node, right], line=int(op["line"]))
        return node

    def parse_logical_not(self) -> ASTNode:
        if self.peek_type() == "NOT":
            op = self.consume()
            operand = self.parse_logical_not()
            return ASTNode("LogicalNot", children=[operand], line=int(op["line"]))
        return self.parse_comparison()

    def parse_comparison(self) -> ASTNode:
        left = self.parse_expr()
        comp_ops = ("LT", "GT", "LTEQ", "GTEQ", "EQEQ", "NEQ")
        if self.peek_type() in comp_ops:
            op = self.consume()
            right = self.parse_expr()
            return ASTNode(
                "Comparison",
                value=op["value"],
                children=[left, right],
                line=int(op["line"]),
            )
        return left

    def parse_expr(self) -> ASTNode:
        node = self.parse_term()
        while self.peek_type() in ("PLUS", "MINUS"):
            op = self.consume()
            right = self.parse_term()
            node = ASTNode(
                "BinaryOp",
                value=op["value"],
                children=[node, right],
                line=int(op["line"]),
            )
        return node

    def parse_term(self) -> ASTNode:
        node = self.parse_factor()
        while self.peek_type() in ("MUL", "DIV", "MOD"):
            op = self.consume()
            right = self.parse_factor()
            node = ASTNode(
                "BinaryOp",
                value=op["value"],
                children=[node, right],
                line=int(op["line"]),
            )
        return node

    def parse_factor(self) -> ASTNode:
        token = self.peek()
        if token is None:
            raise CompilerError("Syntax", "Unexpected End of File", 0, 0)
        ttype = str(token["type"])

        if ttype == "NUMBER":
            self.consume()
            return ASTNode("Literal", value=token["value"], line=int(token["line"]))
        if ttype == "STRING":
            self.consume()
            return ASTNode("StringLiteral", value=token["value"], line=int(token["line"]))
        if ttype == "ID":
            # Could be function call
            if self.pos + 1 < len(self.tokens) and self.tokens[self.pos + 1]["type"] == "LPAREN":
                return self.parse_func_call_expr()
            self.consume()
            return ASTNode("Variable", value=token["value"], line=int(token["line"]))
        if ttype == "LPAREN":
            self.consume()
            node = self.parse_expr()
            self.consume("RPAREN")
            return node
        if ttype == "MINUS":
            self.consume()
            operand = self.parse_factor()
            return ASTNode("UnaryMinus", children=[operand], line=int(token["line"]))

        self.consume()  # advance to avoid infinite loop
        raise CompilerError(
            "Syntax",
            f"Unexpected token '{token['value']}'",
            int(token["line"]),
            int(token["column"]),
        )


# ==========================================
# 5. SEMANTIC ANALYZER
# ==========================================
class SemanticAnalyzer:
    def __init__(self) -> None:
        self.scopes: List[Dict[str, Dict[str, Any]]] = [{}]  # scope stack
        self.functions: Dict[str, int] = {}  # func name -> param count
        self.warnings: List[str] = []
        self.all_symbols: Dict[str, Dict[str, Any]] = {}  # flat view for display
        self._address_counter = 0

    @property
    def current_scope(self) -> Dict[str, Dict[str, Any]]:
        return self.scopes[-1]

    def push_scope(self) -> None:
        self.scopes.append({})

    def pop_scope(self) -> None:
        scope = self.scopes.pop()
        # Warn about unused variables
        for var_name, info in scope.items():
            if not info.get("used", False) and var_name not in self.functions:
                self.warnings.append(f"Variable '{var_name}' declared at line {info['line']} is never used")

    def define_var(self, name: str, line: int) -> None:
        addr = hex(0x5000 + self._address_counter * 8)
        self._address_counter += 1
        entry = {
            "type": "FLOAT",
            "initialized": True,
            "line": line,
            "address": addr,
            "scope_depth": len(self.scopes) - 1,
            "used": False,
        }
        self.current_scope[name] = entry
        self.all_symbols[name] = entry

    def lookup_var(self, name: str) -> Optional[Dict[str, Any]]:
        for scope in reversed(self.scopes):
            if name in scope:
                return scope[name]
        return None

    def analyze(self, node: ASTNode) -> None:
        handler = getattr(self, f"_analyze_{node.kind}", None)
        if handler is not None:
            handler(node)
        else:
            for child in node.children:
                self.analyze(child)

    def _analyze_Program(self, node: ASTNode) -> None:
        for child in node.children:
            self.analyze(child)
        # Check unused in global scope
        for var_name, info in self.scopes[0].items():
            if not info.get("used", False) and var_name not in self.functions:
                self.warnings.append(f"Variable '{var_name}' declared at line {info['line']} is never used")

    def _analyze_Assignment(self, node: ASTNode) -> None:
        self.analyze(node.children[0])
        self.define_var(str(node.value), node.line)

    def _analyze_Variable(self, node: ASTNode) -> None:
        info = self.lookup_var(str(node.value))
        if info is None:
            raise CompilerError(
                "Semantic",
                f"Usage of undefined variable '{node.value}'",
                node.line,
                0,
            )
        info["used"] = True

    def _analyze_FuncDecl(self, node: ASTNode) -> None:
        name = str(node.value)
        params = [c for c in node.children if c.kind == "Param"]
        body = node.children[-1]  # last child is the body block
        self.functions[name] = len(params)
        self.push_scope()
        for p in params:
            self.define_var(str(p.value), p.line)
        self.analyze(body)
        self.pop_scope()

    def _analyze_FuncCall(self, node: ASTNode) -> None:
        name = str(node.value)
        if name not in self.functions:
            raise CompilerError("Semantic", f"Call to undefined function '{name}'", node.line, 0)
        expected = self.functions[name]
        actual = len(node.children)
        if expected != actual:
            raise CompilerError(
                "Semantic",
                f"Function '{name}' expects {expected} args but got {actual}",
                node.line,
                0,
            )
        for child in node.children:
            self.analyze(child)

    def _analyze_ReturnStmt(self, node: ASTNode) -> None:
        for child in node.children:
            self.analyze(child)

    def _analyze_ForLoop(self, node: ASTNode) -> None:
        for child in node.children:
            self.analyze(child)

    def _analyze_BinaryOp(self, node: ASTNode) -> None:
        for child in node.children:
            self.analyze(child)

    def _analyze_Comparison(self, node: ASTNode) -> None:
        for child in node.children:
            self.analyze(child)

    def _analyze_LogicalOp(self, node: ASTNode) -> None:
        for child in node.children:
            self.analyze(child)

    def _analyze_LogicalNot(self, node: ASTNode) -> None:
        for child in node.children:
            self.analyze(child)

    def _analyze_IfStatement(self, node: ASTNode) -> None:
        for child in node.children:
            self.analyze(child)

    def _analyze_WhileLoop(self, node: ASTNode) -> None:
        for child in node.children:
            self.analyze(child)

    def _analyze_PrintCall(self, node: ASTNode) -> None:
        for child in node.children:
            self.analyze(child)

    def _analyze_Block(self, node: ASTNode) -> None:
        for child in node.children:
            self.analyze(child)

    def _analyze_UnaryMinus(self, node: ASTNode) -> None:
        self.analyze(node.children[0])

    def _analyze_StringLiteral(self, node: ASTNode) -> None:
        pass  # Strings are always valid


# ==========================================
# 6. INTERMEDIATE CODE & OPTIMIZER
# ==========================================
class IRGenerator:
    def __init__(self) -> None:
        self.temp_counter = 0
        self.label_counter = 0
        self.tac: List[Dict[str, Any]] = []
        self.string_pool: Dict[str, str] = {}  # label -> string value

    def new_temp(self) -> str:
        self.temp_counter += 1
        return f"t{self.temp_counter}"

    def new_label(self) -> str:
        self.label_counter += 1
        return f"L{self.label_counter}"

    def new_string(self, value: str) -> str:
        label = f"_str{len(self.string_pool)}"
        self.string_pool[label] = value
        return label

    def generate(self, node: ASTNode) -> Optional[str]:
        handler = getattr(self, f"_gen_{node.kind}", None)
        if handler is not None:
            return handler(node)
        return None

    def _gen_Program(self, node: ASTNode) -> None:
        for child in node.children:
            self.generate(child)

    def _gen_Block(self, node: ASTNode) -> None:
        for child in node.children:
            self.generate(child)

    def _gen_Literal(self, node: ASTNode) -> str:
        return str(node.value)

    def _gen_StringLiteral(self, node: ASTNode) -> str:
        label = self.new_string(str(node.value))
        return label

    def _gen_Variable(self, node: ASTNode) -> str:
        return str(node.value)

    def _gen_UnaryMinus(self, node: ASTNode) -> str:
        operand = self.generate(node.children[0])
        temp = self.new_temp()
        self.tac.append({"op": "NEG", "arg1": operand, "arg2": None, "res": temp})
        return temp

    def _gen_BinaryOp(self, node: ASTNode) -> str:
        left = self.generate(node.children[0])
        right = self.generate(node.children[1])
        temp = self.new_temp()
        self.tac.append({"op": str(node.value), "arg1": left, "arg2": right, "res": temp})
        return temp

    def _gen_Comparison(self, node: ASTNode) -> str:
        left = self.generate(node.children[0])
        right = self.generate(node.children[1])
        temp = self.new_temp()
        self.tac.append({"op": str(node.value), "arg1": left, "arg2": right, "res": temp})
        return temp

    def _gen_LogicalOp(self, node: ASTNode) -> str:
        left = self.generate(node.children[0])
        right = self.generate(node.children[1])
        temp = self.new_temp()
        self.tac.append({"op": str(node.value), "arg1": left, "arg2": right, "res": temp})
        return temp

    def _gen_LogicalNot(self, node: ASTNode) -> str:
        operand = self.generate(node.children[0])
        temp = self.new_temp()
        self.tac.append({"op": "NOT", "arg1": operand, "arg2": None, "res": temp})
        return temp

    def _gen_Assignment(self, node: ASTNode) -> None:
        val = self.generate(node.children[0])
        self.tac.append({"op": "=", "arg1": val, "arg2": None, "res": str(node.value)})

    def _gen_IfStatement(self, node: ASTNode) -> None:
        cond = self.generate(node.children[0])
        else_label = self.new_label()
        end_label = self.new_label()

        self.tac.append({"op": "IF_FALSE", "arg1": cond, "arg2": None, "res": else_label})
        self.generate(node.children[1])  # then block

        if len(node.children) == 3:
            self.tac.append({"op": "GOTO", "arg1": None, "arg2": None, "res": end_label})
            self.tac.append({"op": "LABEL", "arg1": None, "arg2": None, "res": else_label})
            self.generate(node.children[2])  # else block
            self.tac.append({"op": "LABEL", "arg1": None, "arg2": None, "res": end_label})
        else:
            self.tac.append({"op": "LABEL", "arg1": None, "arg2": None, "res": else_label})

    def _gen_WhileLoop(self, node: ASTNode) -> None:
        start_label = self.new_label()
        end_label = self.new_label()

        self.tac.append({"op": "LABEL", "arg1": None, "arg2": None, "res": start_label})
        cond = self.generate(node.children[0])
        self.tac.append({"op": "IF_FALSE", "arg1": cond, "arg2": None, "res": end_label})
        self.generate(node.children[1])  # body
        self.tac.append({"op": "GOTO", "arg1": None, "arg2": None, "res": start_label})
        self.tac.append({"op": "LABEL", "arg1": None, "arg2": None, "res": end_label})

    def _gen_ForLoop(self, node: ASTNode) -> None:
        # for (init; cond; update) { body }
        self.generate(node.children[0])  # init
        start_label = self.new_label()
        end_label = self.new_label()

        self.tac.append({"op": "LABEL", "arg1": None, "arg2": None, "res": start_label})
        cond = self.generate(node.children[1])
        self.tac.append({"op": "IF_FALSE", "arg1": cond, "arg2": None, "res": end_label})
        self.generate(node.children[3])  # body
        self.generate(node.children[2])  # update
        self.tac.append({"op": "GOTO", "arg1": None, "arg2": None, "res": start_label})
        self.tac.append({"op": "LABEL", "arg1": None, "arg2": None, "res": end_label})

    def _gen_FuncDecl(self, node: ASTNode) -> None:
        name = str(node.value)
        params = [c for c in node.children if c.kind == "Param"]
        body = node.children[-1]
        self.tac.append({"op": "FUNC_BEGIN", "arg1": name, "arg2": len(params), "res": None})
        for i, p in enumerate(params):
            self.tac.append({"op": "PARAM_RECV", "arg1": i, "arg2": None, "res": str(p.value)})
        self.generate(body)
        self.tac.append({"op": "FUNC_END", "arg1": name, "arg2": None, "res": None})

    def _gen_FuncCall(self, node: ASTNode) -> str:
        name = str(node.value)
        args = []
        for child in node.children:
            args.append(self.generate(child))
        for a in args:
            self.tac.append({"op": "PARAM", "arg1": a, "arg2": None, "res": None})
        temp = self.new_temp()
        self.tac.append({"op": "CALL", "arg1": name, "arg2": len(args), "res": temp})
        return temp

    def _gen_ReturnStmt(self, node: ASTNode) -> None:
        val = self.generate(node.children[0])
        self.tac.append({"op": "RET", "arg1": val, "arg2": None, "res": None})

    def _gen_PrintCall(self, node: ASTNode) -> None:
        val = self.generate(node.children[0])
        self.tac.append({"op": "PRINT", "arg1": val, "arg2": None, "res": None})


class Optimizer:
    @staticmethod
    def fold_constants(tac: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        optimized: List[Dict[str, Any]] = []
        value_map: Dict[str, str] = {}

        for instr in tac:
            op = instr["op"]
            a1 = instr["arg1"]
            a2 = instr["arg2"]
            res = instr["res"]

            # Copy propagation: resolve known values
            if a1 is not None and str(a1) in value_map:
                a1 = value_map[str(a1)]
            if a2 is not None and str(a2) in value_map:
                a2 = value_map[str(a2)]

            # Constant folding for arithmetic ops
            if op in ("+", "-", "*", "/", "%"):
                try:
                    fa1 = float(str(a1))
                    fa2 = float(str(a2))
                    if op == "/" and fa2 == 0:
                        optimized.append({"op": op, "arg1": a1, "arg2": a2, "res": res})
                        continue
                    if op == "%" and fa2 == 0:
                        optimized.append({"op": op, "arg1": a1, "arg2": a2, "res": res})
                        continue
                    ops = {
                        "+": fa1 + fa2,
                        "-": fa1 - fa2,
                        "*": fa1 * fa2,
                        "/": fa1 / fa2,
                        "%": fa1 % fa2,
                    }
                    val = ops[op]
                    if val == int(val):
                        val = int(val)
                    value_map[str(res)] = str(val)
                    optimized.append({"op": "=", "arg1": val, "arg2": None, "res": res, "note": "Folded"})
                    continue
                except (ValueError, TypeError):
                    pass

            # Track simple copies for propagation
            if op == "=" and a2 is None and res is not None:
                value_map[str(res)] = str(a1)

            optimized.append({"op": op, "arg1": a1, "arg2": a2, "res": res})

        return optimized

    @staticmethod
    def dead_code_elimination(tac: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Remove unreachable code after unconditional GOTOs."""
        optimized: List[Dict[str, Any]] = []
        skip = False
        eliminated = 0

        for instr in tac:
            if skip:
                if instr["op"] == "LABEL":
                    skip = False
                    optimized.append(instr)
                else:
                    eliminated += 1
                continue

            optimized.append(instr)
            if instr["op"] == "GOTO":
                skip = True

        # Add metadata about elimination
        if eliminated > 0:
            for i in range(len(optimized)):
                if "note" not in optimized[i]:
                    continue
            # Tag for display
            optimized.append({"op": "META", "arg1": f"{eliminated} dead instructions removed",
                              "arg2": None, "res": None, "note": "DCE"})

        return optimized


# ==========================================
# 7. CODE GENERATOR (x86-64 Assembly)
# ==========================================
COMP_TO_JMP: Dict[str, str] = {
    "<": "JL", ">": "JG", "<=": "JLE", ">=": "JGE",
    "==": "JE", "!=": "JNE",
}


class CodeGenerator:
    @staticmethod
    def to_asm(tac: List[Dict[str, Any]], symbols: Dict[str, Any],
               string_pool: Optional[Dict[str, str]] = None) -> List[str]:
        asm: List[str] = [
            "; ──── CompilEX Ultra x86-64 v6.0 ────",
            "SECTION .data",
        ]
        for var in symbols:
            asm.append(f"  {var} dq 0.0")
        asm.append('  fmt db "%d", 10, 0')
        asm.append('  fmt_s db "%s", 10, 0')

        # String pool
        if string_pool:
            for label, val in string_pool.items():
                # Remove quotes
                clean = val.strip('"')
                asm.append(f'  {label} db "{clean}", 0')

        asm.extend(["", "SECTION .text", "GLOBAL _start", "extern printf", "", "_start:"])

        for instr in tac:
            if instr["op"] == "META":
                continue
            res = instr["res"]
            op = instr["op"]
            a1 = instr["arg1"]
            a2 = instr["arg2"]

            if op == "LABEL":
                asm.append(f"{res}:")
            elif op == "GOTO":
                asm.append(f"  JMP {res}")
            elif op == "IF_FALSE":
                asm.append(f"  CMP {a1}, 0")
                asm.append(f"  JE  {res}")
            elif op == "=":
                asm.append(f"  MOV RAX, {a1}")
                asm.append(f"  MOV [{res}], RAX")
            elif op == "+":
                asm.append(f"  MOV RAX, {a1}")
                asm.append(f"  ADD RAX, {a2}")
                asm.append(f"  MOV [{res}], RAX")
            elif op == "-":
                asm.append(f"  MOV RAX, {a1}")
                asm.append(f"  SUB RAX, {a2}")
                asm.append(f"  MOV [{res}], RAX")
            elif op == "*":
                asm.append(f"  MOV RAX, {a1}")
                asm.append(f"  IMUL RAX, {a2}")
                asm.append(f"  MOV [{res}], RAX")
            elif op == "/":
                asm.append(f"  MOV RAX, {a1}")
                asm.append(f"  XOR RDX, RDX")
                asm.append(f"  MOV RBX, {a2}")
                asm.append(f"  IDIV RBX")
                asm.append(f"  MOV [{res}], RAX")
            elif op == "%":
                asm.append(f"  MOV RAX, {a1}")
                asm.append(f"  XOR RDX, RDX")
                asm.append(f"  MOV RBX, {a2}")
                asm.append(f"  IDIV RBX")
                asm.append(f"  MOV [{res}], RDX  ; remainder")
            elif op == "NEG":
                asm.append(f"  MOV RAX, {a1}")
                asm.append(f"  NEG RAX")
                asm.append(f"  MOV [{res}], RAX")
            elif op == "NOT":
                asm.append(f"  MOV RAX, {a1}")
                asm.append(f"  XOR RAX, 1")
                asm.append(f"  MOV [{res}], RAX")
            elif op == "&&":
                asm.append(f"  MOV RAX, {a1}")
                asm.append(f"  AND RAX, {a2}")
                asm.append(f"  MOV [{res}], RAX")
            elif op == "||":
                asm.append(f"  MOV RAX, {a1}")
                asm.append(f"  OR RAX, {a2}")
                asm.append(f"  MOV [{res}], RAX")
            elif op in COMP_TO_JMP:
                jmp = COMP_TO_JMP[op]
                set_lbl = f"_set_{res}"
                done_lbl = f"_done_{res}"
                asm.append(f"  MOV RAX, {a1}")
                asm.append(f"  CMP RAX, {a2}")
                asm.append(f"  {jmp} {set_lbl}")
                asm.append(f"  MOV QWORD [{res}], 0")
                asm.append(f"  JMP {done_lbl}")
                asm.append(f"{set_lbl}:")
                asm.append(f"  MOV QWORD [{res}], 1")
                asm.append(f"{done_lbl}:")
            elif op == "FUNC_BEGIN":
                asm.append(f"")
                asm.append(f"; ─── Function: {a1} ───")
                asm.append(f"{a1}:")
                asm.append(f"  PUSH RBP")
                asm.append(f"  MOV RBP, RSP")
            elif op == "FUNC_END":
                asm.append(f"  MOV RSP, RBP")
                asm.append(f"  POP RBP")
                asm.append(f"  RET")
                asm.append(f"; ─── End {a1} ───")
            elif op == "PARAM":
                asm.append(f"  PUSH {a1}")
            elif op == "PARAM_RECV":
                asm.append(f"  MOV [{res}], [RBP+{16 + int(a1) * 8}]")
            elif op == "CALL":
                asm.append(f"  CALL {a1}")
                if a2 and int(a2) > 0:
                    asm.append(f"  ADD RSP, {int(a2) * 8}  ; clean args")
                asm.append(f"  MOV [{res}], RAX")
            elif op == "RET":
                asm.append(f"  MOV RAX, {a1}")
                asm.append(f"  MOV RSP, RBP")
                asm.append(f"  POP RBP")
                asm.append(f"  RET")
            elif op == "PRINT":
                asm.append(f"  MOV RSI, {a1}")
                asm.append(f"  LEA RDI, [fmt]")
                asm.append(f"  XOR RAX, RAX")
                asm.append(f"  CALL printf")

        asm.append("")
        asm.append("  ; Exit syscall")
        asm.append("  MOV RAX, 60")
        asm.append("  XOR RDI, RDI")
        asm.append("  SYSCALL")
        return asm


# ==========================================
# 8. DATA FLOW ANALYZER
# ==========================================
class DataFlowAnalyzer:
    """Compute def-use chains for data-flow visualization."""

    @staticmethod
    def analyze(tac: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        defs: Dict[str, List[int]] = {}  # var -> [def instruction indices]
        uses: Dict[str, List[int]] = {}  # var -> [use instruction indices]

        for i, instr in enumerate(tac):
            if instr["op"] == "META":
                continue
            # Record definitions
            if instr["res"] and instr["op"] not in ("LABEL", "GOTO", "IF_FALSE", "FUNC_BEGIN", "FUNC_END"):
                defs.setdefault(str(instr["res"]), []).append(i)
            # Record uses
            if instr["arg1"] is not None and instr["op"] not in ("LABEL", "FUNC_BEGIN", "FUNC_END"):
                uses.setdefault(str(instr["arg1"]), []).append(i)
            if instr["arg2"] is not None:
                uses.setdefault(str(instr["arg2"]), []).append(i)

        chains: List[Dict[str, Any]] = []
        for var in defs:
            chains.append({
                "variable": var,
                "definitions": defs[var],
                "uses": uses.get(var, []),
            })
        return chains


# ==========================================
# FORMATTING HELPERS
# ==========================================
def format_tac(tac_list: List[Dict[str, Any]]) -> List[str]:
    """Format TAC instructions for display."""
    lines: List[str] = []
    for i in tac_list:
        op = i["op"]
        if op == "META":
            lines.append(f"  ; {i['arg1']}")
            continue
        if op == "LABEL":
            lines.append(f"{i['res']}:")
        elif op == "GOTO":
            lines.append(f"  GOTO {i['res']}")
        elif op == "IF_FALSE":
            lines.append(f"  IF_FALSE {i['arg1']} GOTO {i['res']}")
        elif op == "PRINT":
            lines.append(f"  PRINT {i['arg1']}")
        elif op == "=":
            lines.append(f"  {i['res']} = {i['arg1']}")
        elif op == "NEG":
            lines.append(f"  {i['res']} = -{i['arg1']}")
        elif op == "NOT":
            lines.append(f"  {i['res']} = !{i['arg1']}")
        elif op == "FUNC_BEGIN":
            lines.append(f"FUNC {i['arg1']}({i['arg2']} params):")
        elif op == "FUNC_END":
            lines.append(f"END_FUNC {i['arg1']}")
        elif op == "PARAM":
            lines.append(f"  PARAM {i['arg1']}")
        elif op == "PARAM_RECV":
            lines.append(f"  {i['res']} = PARAM[{i['arg1']}]")
        elif op == "CALL":
            lines.append(f"  {i['res']} = CALL {i['arg1']}({i['arg2']} args)")
        elif op == "RET":
            lines.append(f"  RETURN {i['arg1']}")
        elif i["arg2"] is not None:
            lines.append(f"  {i['res']} = {i['arg1']} {op} {i['arg2']}")
        else:
            lines.append(f"  {i['res']} = {i['arg1']}")
    return lines


def format_opt(opt_list: List[Dict[str, Any]]) -> List[str]:
    """Format optimized TAC for display."""
    lines: List[str] = []
    for i in opt_list:
        op = i["op"]
        tag = ""
        if "note" in i:
            tag = f" ◀ {i['note']}"
        if op == "META":
            lines.append(f"  ; {i['arg1']}{tag}")
            continue
        if op == "LABEL":
            lines.append(f"{i['res']}:")
        elif op == "GOTO":
            lines.append(f"  GOTO {i['res']}")
        elif op == "IF_FALSE":
            lines.append(f"  IF_FALSE {i['arg1']} GOTO {i['res']}")
        elif op == "PRINT":
            lines.append(f"  PRINT {i['arg1']}")
        elif op == "=":
            lines.append(f"  {i['res']} = {i['arg1']}{tag}")
        elif op == "NEG":
            lines.append(f"  {i['res']} = -{i['arg1']}{tag}")
        elif op == "NOT":
            lines.append(f"  {i['res']} = !{i['arg1']}{tag}")
        elif op == "FUNC_BEGIN":
            lines.append(f"FUNC {i['arg1']}({i['arg2']} params):")
        elif op == "FUNC_END":
            lines.append(f"END_FUNC {i['arg1']}")
        elif op == "PARAM":
            lines.append(f"  PARAM {i['arg1']}")
        elif op == "PARAM_RECV":
            lines.append(f"  {i['res']} = PARAM[{i['arg1']}]")
        elif op == "CALL":
            lines.append(f"  {i['res']} = CALL {i['arg1']}({i['arg2']} args)")
        elif op == "RET":
            lines.append(f"  RETURN {i['arg1']}")
        elif i["arg2"] is not None:
            lines.append(f"  {i['res']} = {i['arg1']} {op} {i['arg2']}{tag}")
        else:
            lines.append(f"  {i['res']} = {i['arg1']}{tag}")
    return lines


# ==========================================
# API INTEGRATION
# ==========================================
class CompilationRequest(BaseModel):
    code: str


@app.post("/compile")
async def start_compilation(req: CompilationRequest) -> Dict[str, Any]:
    stages_meta: List[Dict[str, Any]] = []
    try:
        # Step 1: Lexical Analysis
        t0 = time.perf_counter()
        lexer = Lexer(req.code)
        tokens = lexer.tokenize()
        t1 = time.perf_counter()
        stages_meta.append({
            "name": "Lexical Analysis",
            "duration_ms": round((t1 - t0) * 1000, 3),
            "output_count": len(tokens),
            "status": "success",
        })

        # Step 2: Syntax Analysis (Parsing)
        t0 = time.perf_counter()
        parser = Parser(tokens)
        ast = parser.parse_program()
        t1 = time.perf_counter()
        stages_meta.append({
            "name": "Syntax Analysis",
            "duration_ms": round((t1 - t0) * 1000, 3),
            "output_count": ast.count_nodes(),
            "status": "success",
        })

        # Step 3: Semantic Analysis
        t0 = time.perf_counter()
        sem = SemanticAnalyzer()
        sem.analyze(ast)
        t1 = time.perf_counter()
        stages_meta.append({
            "name": "Semantic Analysis",
            "duration_ms": round((t1 - t0) * 1000, 3),
            "output_count": len(sem.all_symbols),
            "status": "success",
        })

        # Step 4: IR Generation
        t0 = time.perf_counter()
        ir_gen = IRGenerator()
        ir_gen.generate(ast)
        t1 = time.perf_counter()
        stages_meta.append({
            "name": "IR Generation",
            "duration_ms": round((t1 - t0) * 1000, 3),
            "output_count": len(ir_gen.tac),
            "status": "success",
        })

        # Step 5: Optimization (constant folding + dead code elimination)
        t0 = time.perf_counter()
        opt = Optimizer.fold_constants(ir_gen.tac)
        opt = Optimizer.dead_code_elimination(opt)
        t1 = time.perf_counter()
        stages_meta.append({
            "name": "Optimization",
            "duration_ms": round((t1 - t0) * 1000, 3),
            "output_count": len(opt),
            "status": "success",
        })

        # Step 6: Code Generation
        t0 = time.perf_counter()
        asm = CodeGenerator.to_asm(opt, sem.all_symbols, ir_gen.string_pool)
        t1 = time.perf_counter()
        stages_meta.append({
            "name": "Code Generation",
            "duration_ms": round((t1 - t0) * 1000, 3),
            "output_count": len(asm),
            "status": "success",
        })

        # Step 7: Data Flow Analysis
        t0 = time.perf_counter()
        data_flow = DataFlowAnalyzer.analyze(ir_gen.tac)
        t1 = time.perf_counter()
        stages_meta.append({
            "name": "Data Flow Analysis",
            "duration_ms": round((t1 - t0) * 1000, 3),
            "output_count": len(data_flow),
            "status": "success",
        })

        # Build AST text tree (root has no prefix)
        ast_text_lines: List[str] = []
        root_label = f"{ast.kind}"
        ast_text_lines.append(root_label)
        for idx, child in enumerate(ast.children):
            ast_text_lines.append(
                child.to_text_tree("", idx == len(ast.children) - 1).rstrip("\n")
            )
        ast_text = "\n".join(ast_text_lines)

        result: Dict[str, Any] = {
            "status": "Success",
            "lex": tokens,
            "ast": ast.to_dict(),
            "ast_text": ast_text,
            "ast_nodes": ast.to_flat_tree(),
            "symbols": sem.all_symbols,
            "warnings": sem.warnings,
            "tac": format_tac(ir_gen.tac),
            "tac_raw": ir_gen.tac,
            "opt": format_opt(opt),
            "data_flow": data_flow,
            "asm": asm,
            "stages_meta": stages_meta,
            "stats": {
                "token_count": len(tokens),
                "ast_nodes": ast.count_nodes(),
                "ast_depth": ast.max_depth(),
                "tac_instructions": len(ir_gen.tac),
                "optimized_instructions": len(opt),
                "asm_lines": len(asm),
                "symbols_count": len(sem.all_symbols),
                "warnings_count": len(sem.warnings),
            },
        }

        compilation_history.appendleft({
            "code": req.code[:80],
            "status": "Success",
            "token_count": len(tokens),
            "tac_count": len(ir_gen.tac),
        })

        return result

    except CompilerError as e:
        # Record which stage failed
        failed_stage = e.stage
        stages_meta.append({
            "name": f"{failed_stage} Analysis",
            "duration_ms": 0,
            "output_count": 0,
            "status": "error",
        })

        compilation_history.appendleft({
            "code": req.code[:80],
            "status": f"Error ({e.stage})",
            "token_count": 0,
            "tac_count": 0,
        })
        return {
            "error": {
                "stage": e.stage,
                "message": e.message,
                "line": e.line,
                "col": e.column,
            },
            "stages_meta": stages_meta,
        }
    except Exception as e:
        return {
            "error": {
                "stage": "Internal",
                "message": str(e),
                "line": 0,
                "col": 0,
            },
            "stages_meta": stages_meta,
        }


@app.get("/history")
async def get_history() -> List[Dict[str, Any]]:
    return list(compilation_history)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8001)