# Blood: working language specification (non-normative)

> **Disclaimer — best guess specification:** This is my best guess at the Blood language specification, not an authoritative specification. If anything here conflicts with the Blood compiler or other observed Blood behavior, resolve the discrepancy in favor of the compiler or observed behavior, not this document. Update this reference when such discrepancies are discovered.

**Snapshot:** upstream `anomalyco/blood` branch `dev`, consulted 2026-12-23.
**Local toolchain:** `blood 0.0.19 (#5e13f0cd, store vintage #c0ae8ad1)`, Linux x86-64, Clang 19.1.7.
**Purpose:** reference for an agent writing, reading, or evaluating Blood code. This is a synthesized specification, not the project's normative grammar or a promise of soundness. Blood is pre-alpha; the compiler version and the development branch can disagree. Prefer the installed compiler, its `blood guide`/typed signatures, and executable tests when resolving ambiguity.

## 1. Language model

Blood is a compiled systems language targeting native machine code and WebAssembly. Its central design is value ownership without a tracing GC; services (authority/dependency injection), typed failures, and scoped concurrency; incremental checking and testing backed by a persistent store. The compiler checks ownership but upstream explicitly acknowledges gaps. Do not assume complete memory safety, backward compatibility, or audited cryptography/TLS. Crypto/TLS are not production-ready.

Three independent facets of a function signature:

- **Value types and access mode:** read loan, exclusive mutable loan, or ownership transfer.
- **Required services:** `needs { S, ... }` grants typed capability evidence, e.g. I/O. A provider layer selects implementations.
- **Recoverable failures:** `fails { E, ... }` specifies the errors a call may propagate. These are distinct from traps and from ordinary `Result<T,E>` values.

A useful mental model is an affine/linear typed expression language with non-lexical loans and statically resolved effect implementations. This model is an interpretation of the docs, not a claim that formal inference rules have been published.

## 2. Source structure and notation

Each `.blood` source file belongs to a package. A dotted namespace declaration applies until another declaration or EOF. There is no import syntax; use fully qualified dot paths, same-namespace names and `@prelude` names (e.g. Vec, Map, Set, Option, Result, Box, Copy, Eq, Ordering, NotFound, Shared, Mutex, Atomic). No Rust-style `::`.

```blood
namespace example.math

const LIMIT: u64 = 100

@derive(Copy)
pub struct Counter { pub n: u64 = 0 }

pub fn Counter.bump(mut c: Counter) {
    c.n += 1
}

pub fn double(n: u64) -> u64 { n * 2 }

test "counter advances" {
    let c = Counter {}
    c.bump()
    assert c.n == 1
}
```

### 2.1 Lexical conventions
- One statement per line is canonical; semicolons are optional, including on the same line. `//` is a line comment, `///` documents a declaration. Block comments are rejected.
- Snake case: functions, fields, files, ordinary names; UpperCamelCase: types, variants, services and layers. App directory/package names may be kebab-case.
- `r#keyword` escapes a reserved identifier, e.g. `std.r#test`. Old keywords such as `region` and `recur` remain reserved.
- Numeric suffixes (`1u64`, `8.0f32`) or type annotations supply context. Numeric literals do not have a universal default type. Use underscores in numbers. Favor inference from a typed operand/slot.
- An ASCII character literal is an integer given the expected type (`'a'`, `'\n'`, `'\0'`); no `b'x'`. A literal without type context can be rejected.
- Raw strings `r"..."` and `r#"..."#` suppress escapes/interpolation; triple-quoted block strings strip closing indentation, require an initial newline and interpolate.
- Trailing-brace closure syntax attaches on the same line; parenthesize calls/callbacks in control headers.

### 2.2 Visibility and names
Explicitly mark exported definitions/fields `pub` and local ones `priv`. Bare items are public in the current implementation; upstream intends more restrictive defaults. Same package/namespace sibling files may refer to a private *free function* by its short name; private methods are file-local. A public dotted name is unique across packages; multiple declarations of the same qualified symbol in one package are illegal regardless of file/visibility. Locals may shadow global names.

Private fields restrict foreign construction, destructuring, struct updates, mutation and exclusive borrows. The defining package and exact namespace/type companions define the access boundary; plain reads of user fields may be allowed beyond it, unlike private std/compiler fields. Linear nominal values are more strongly sealed: construct/destructure only within the type's home, expose constructor/consuming operations externally.

A companion `fn T.f(x: T, ...)` is callable as `x.f(...)`. By convention constructors are `T.new`, `T.from_*`, `T.with_capacity`, or `T.open` for resources.

### 2.3 Indicative syntax (not exhaustive EBNF)
This grammar sketches the widely documented canonical forms; it omits parser trivia, attributes' internal grammar, ABI/service edge cases and all legacy spellings. A trailing expression is the value of a block.

```text
source        ::= (namespace-decl | item)*
namespace-decl::= "namespace" dotted-name
item          ::= attrs? visibility? (fn | const | struct | enum | type | trait
                                     | impl | service | layer | bundle | test)
visibility    ::= "pub" | "priv"
fn            ::= "fn" name type-params? "(" params? ")" ("->" type)?
                   needs? fails? contracts? block
params        ::= param ("," param)* ","?
param         ::= ("mut" | "move" | "view")? name ":" type
needs         ::= "needs" "{" service-list "}"
fails         ::= "fails" "{" error-type-list "}"
contracts     ::= ("requires" expr)? ("ensures" "{" name "=>" expr "}")?
type          ::= dotted-name type-args? | "view" type | "[" type "]"
                | "[" type ";" const-expr "]" | "(" types? ")" | closure-type
closure-type  ::= param-type "->" type ("from" "{" names "}")? ("fails" E)?
block         ::= "{" statements? trailing-expr? "}"
let           ::= "let" pattern (":" type)? "=" expr ("else" block)?
match         ::= "match" expr "{" (pattern ("if" expr)? "=>" expr ","?)+ "}"
for           ::= "for" name "in" ("mut" | "move")? expr block ("else" block)?
loop          ::= "loop" ("(" state-bindings ")")? block
call          ::= expr "(" args? ")" trailing-closure?
closure       ::= "{" binders "=>" body "}" | "{ =>" body "}"
test          ::= "test" string ("(" params ")")? block
```

Notable documented syntax missing from sketch: return-origin clause `from { a, b }`; service defaults, extern declarations, layer constructors, attributes and generics with constraints; named call arguments; zero-argument trailing callbacks. Do not infer additional accepted syntax from this notation.

## 3. Types, values and operators

### 3.1 Core value forms
| Form | Meaning |
| --- | --- |
| u8, u16, u32, u64; i8, i16, i32, i64 | Fixed-width unsigned/signed integers (no usize) |
| f32, f64 | Floating-point; f16 also exists for layout/SIMD per extended reference |
| bool, () | Boolean and unit |
| str, view str | Owned UTF-8 text; non-owning text view |
| [T; N], [T], mut [T] | Fixed array, borrowed slice, writable slice |
| Vec<T>, Box<T>, Map<K,V>, Set<T> | Owned collection/heap types |
| (A, B) | Tuple; numeric fields .0, .1 |
| Option<T>, Result<T,E> | Ordinary sum types, not the fails effect itself |
| view T | Read-only borrowed value |
| simd<T,N> | SIMD lane vector |

Struct fields may default. Field shorthand binds a same-named local (`Row { n, tag: "" }`); update `Row { n: 8, ..old }` transfers remaining non-Copy fields. Inline recursive struct storage is illegal even if wrapped in Option; use Vec/Box. Enums can recursively own cells.

```blood
pub struct Row { n: u64, label: str = "" }
@derive(Copy, Eq, Show)
pub enum Shape { Origin, Point(u64, u64), Circle { radius: u64 } }

type Percent = u64 where self <= 100
```

Enums:
- Positional `Shape.Point(2, 3)` or `.Point(2, 3)` with expected type.
- Single named field is canonically positional, e.g. `.Circle(4)`; named syntax also exists.
- Multiple named fields use braces. Unit variants have no braces/parens (`.None`, `.Origin`).
- Bare `Some(x)`/ `None` are not value expressions; use a leading dot or type qualifier. Patterns also permit an unqualified variant.
- `Percent(n)` checks the refined type and traps on violation; `Percent.check(n)` returns Option. The compiler may prove a literal or a path-conditioned value satisfies the refinement.

### 3.2 Statements and numeric semantics
`let` locals are mutable by default; no `let mut`. Parameters are read-only by default. Assignment and compound assignments operate on writable places. Ordinary blocks/if/match are expressions. No string addition and no `as` casts.

Precedence, tight to loose (extended reference): unary `- ! ~`; `* / %`; `+ -`; `<< >>`; `&`; `^`; `|`; relational; equality; `is`; `&&`; `||`; `??`; assignment. Binary operators normally left-associate; `??` and assignment right-associate. Parenthesize ambiguous mixes. Postfix operations such as call, index and `?` are used directly on expressions.

Integer arithmetic and bad shift counts are checked even in release builds. Signed division truncates toward zero, remainder has dividend's sign. Divide by zero and signed MIN/-1 (incl. remainder) trap. `@overflow(wrap)` wraps add/sub/mul/neg and masks shift counts, but does not exempt division errors. Explicit `wrapping_add` etc. wrap and `checked_add` etc. fail. Shift right is logical on unsigned, arithmetic on signed.

Binary operands generally must match. Unsigned comparisons widen the smaller width; an unsigned shift count narrower than its unsigned left operand is widened. Arithmetic/bitwise operations and signed operands do not implicitly widen.

Use `x.to_u64()`, `x.to_i32()`, etc. Integer conversions are not checked: narrowing keeps low bits, equal width preserves bits, widening follows source signedness. Float-to-integer truncates and saturates; NaN becomes zero. Check range explicitly when invalid conversion should fail. Comparisons dispatch through Eq/Ord on user types; arithmetic is not overloadable.

## 4. Functions, control flow and patterns

```blood
fn sum_to(n: u64) -> u64 {
    loop (i: u64 = 0, acc: u64 = 0) {
        if i > n { break acc }
        continue(i + 1, acc + i)
    }
}

fn first_positive(xs: [i64]) -> Option<i64> {
    for x in xs {
        if x > 0 { return .Some(x) }
    }
    .None
}

fn doubled(xs: Vec<u64>) -> Vec<u64> {
    [x * 2 for x in xs]
}
```

- `for i in 0..n` is half-open, `1..=n` inclusive. No typed loop binder. A for-else form is documented for searches that find nothing; verify exact control semantics before relying on it.
- `while cond { ... }`, including `while expr is .Some(v)`, works.
- Stateful loop parameters are initialized on entry; every path must exit or supply every next-state value with `continue(...)`. No `recur` and no guaranteed tail calls. A loop with only continues and no break/return can be rejected as having no result type.
- Bare break/return yield unit; a value passed to break is the loop's result.
- Comprehensions collect values with optional `if` predicate, e.g. `[e.name.clone() for e in entries if e.ok]`.

```blood
fn n(o: Option<u64>) -> u64 {
    match o {
        .Some(v) if v > 0 => v,
        .Some(_) => 0,
        .None => 0,
    }
}

fn print_if_present(o: Option<str>) needs { std.sys.Stdio } {
    if o is .Some(v) { std.sys.Stdio.eprintln(v) }
}
```

Match is exhaustive. Patterns comprise variants, structs, tuples, literals/consts, alternatives `|`, nested and rest `..`; no range/slice patterns. Use `let .Some(v) = x else { return }` for refutable binding. `if x is .Some(v)` binds in the true branch and in a following `&&` condition; `is` is tighter than `??`. Guard evaluation is pure/read-only (no assignment, mut/move, defer, fail or service calls). Consume payloads using `match move x`; a named linear Option is borrowed by `is` unless explicitly moved, while a fresh temporary may transfer.

### 4.1 Contracts
A free function can have `requires condition` and `ensures { result => condition }` after signature clauses. Conditions are pure total bool expressions. They are runtime entry/exit checks, not general static verification; some constant violations may be refused statically and bounds proving can use them. An unsuccessful call skips its ensures. Contracts currently are not supported on trait/impl, service/layer, and intrinsic operations.

## 5. Ownership and memory

### 5.1 Core model
Ownership has three categories:
- **Copy**: bitwise-copy values, primitive scalars and eligible `@derive(Copy)` nominal types.
- **Affine**: by default a non-Copy owned value may be moved or disposed; a clone duplicates ownership when supported.
- **Linear**: `linear struct` / `linear enum`, or data containing linear obligations; an owned value must be consumed/returned exactly once. No silent discard.

Function parameters specify access at the declaration and call (mut/move at free calls and nonreceiver arguments; dot receiver mut implicit):

| Parameter | Effect at the call |
| --- | --- |
| x: T | Read loan, caller retains ownership |
| mut x: T | Exclusive writable loan, must be restored by exit |
| move x: T | Transfer ownership to the callee |

```blood
fn append(mut s: str, t: str) { s.push(t) }
fn store(mut v: Vec<str>, move s: str) { v.push(move s) }

test "ownership example" {
    let text = "alpha"
    append(mut text, " beta")
    let data: Vec<str> = []
    store(mut data, move text)
    assert data[0] == "alpha beta"
}
```

The same location may have many read views or a single writer, not both. Places comprise locals and paths (fields, indices) into storage. A binding holding a view retains a loan to its origins, not ownership. The checker infers origins and uses last use rather than lifetime parameters. Views don't make the referent immortal.

### 5.2 Working ownership rules
1. An explicitly moved value cannot be used until reinitialized; moving one field leaves other fields usable but the whole record incomplete.
2. Read params cannot be moved out or written. Ownership transfer from a local's last use may be implicit in value contexts; at calls use documented mode syntax. Clone a borrowed owner to create an independent owner, or return a view instead.
3. Loan ends at the holder's last use; a live loan prevents mutations invalidating its place. Disjoint sibling fields may remain writable; mutation checking accounts for what a callee actually changes.
4. `v.push(v.len())` is supported via receiver argument scheduling/reservation, but arbitrary aliased call arguments are refused.
5. A mutable borrowed place can be temporarily empty between statements but must be full at return.
6. `v[i]`/field access and regular iteration borrow non-Copy values; do not move from an index. Use `Vec.take`/replace to remove safely. Direct `v[i].n = ...` writes in place.
7. `for x in mut xs` lends each element exclusively; cannot also alias/mutate the source. `for x in move xs` consumes Vec and yields owned items.
8. Return `view T` or a slice derived from a borrowed parameter; origin sets may be constrained by `from { a,b }`. A view of a local cannot escape. A view field or Vec<view T> retains the origin through holder moves/clones.
9. Arena storage ends when its `provide { std.mem.Arena } { ... }` region ends. Do not return it.
10. Owned `str` and Vec<str> do not hold borrowed text; use `view str` and Vec<view str> for that. Annotate a slice local `let tail: view str = s[a..]` to avoid context-triggered copying.

### 5.3 Layout and allocation facts (64-bit implementation, not general ABI)
The buffer representation is 24 bytes (pointer, length, capacity); Vec wraps a buffer, Box is 8B, str is 24B with up to 23 bytes inline. Static and borrowed strings are not freed as owners. There is no general hidden RC/CoW; cloning heap storage normally deep-copies. Recursive enum cells are uniquely owned and headerless. Explicit sharing objects (Shared, Channel/Sink, Waker) can use atomic reference counts. Size/layout can vary with target and repr.

### 5.4 Linear resource discipline
`std.os.Fd`, DirFd, Task<T,E>, Shared<T>, channels and other resource handles are linear. Prefer early registration of deferred consumption. `Option<linear T>` and linear-containing records carry the obligation. Generic algorithms accepting linear values must use `T: ?Discard` (see §6).

`Vec.new_linear<T>()`, push_linear/pop_linear, and drain_with consume linear elements correctly; a normal Vec operation may require Discard. Use `std.mem.take(mut x)`, `replace(mut x, move new)`, and Vec.take/replace rather than moving from an index.

Clone ladder:
1. Borrow: indexing, get_view, get_view_str, view_of/view_of_mut.
2. Move to an owning sink if sole consumer.
3. Duplicate only if necessary: .to_owned() for views, .to_vec() for slices, .clone() for owners.

Do not derive or manually implement Clone; it is structural. Cloning views copies the reference rather than its contents, except exclusive borrows are not cloneable.

## 6. Generics, traits, derives and callbacks

Generic type arguments infer from arguments and expected result when possible; specify `<T>` where needed. Type parameters on functions, trait and impl declarations implicitly require Discard; `T: ?Discard` relaxes this and the body must discharge every linear obligation. Data declarations (struct and enum) have no implicit Discard; explicitly constrain `T: Discard` when needed. Do not combine ?Discard with Discard, Clone or Copy. A generic clone requires a suitable Clone/Copy bound.

Structural traits (Clone, Copy, Discard, Storable, Portable, Shareable) cannot be manually implemented. Clone is synthesized according to fields and ownership category; Copy uses its marker derive on eligible values. Eq and Ord (comparison operators) can derive or implement; Hash, Show, Default, std.Json, std.Draw, std.SoA, bind.Pack, cli.Command, abi.C/Metal, http.Api are examples of generated functionality. Check package-specific derive signatures. Derived Eq/Ord compare enum tags first. Arithmetic operators remain intrinsic.

Closures are **second-class**: pass inline to a callback parameter, do not store closure literals in locals or fields. A closure type can forward a generic failure row `fails E`; the literal cannot independently declare one. Named function pointers use `fn(A) -> R` and are distinct from closure types.

```blood
fn twice<T>(x: T, f: T -> T from { f }) -> T { f(f(x)) }

// call forms
xs.filter { x => x.ok }
xs.sort_by { a, b => b.n.cmp(a.n) }
xs.sort_by { (a: Row, b: Row) -> Ordering => b.n.cmp(a.n) }
retry() { refresh() }
schedule({ => refresh() })
```

The above call forms illustrate syntax, with receiver types and functions supplied by the caller. Callback types: `A -> B` (right-associative), `() -> R`, `(A,B) -> R`, `((A,B)) -> R` for a single tuple, `(mut T) -> R`, `(move T) -> R`. Optional `from { ... }` precedes `fails E`. The latter attaches to the rightmost arrow without parentheses. Explicit return annotation on a closure literal requires parenthesized binders; unannotated binders can inherit mut, but move is explicit. In argument position a zero-arg closure requires `{ => ... }`; an ordinary block runs eagerly. Old pipe spelling may parse, but prefer current braces.

## 7. Effects: services, providers and failures

### 7.1 Services and capability providers
A service declares operations; a layer supplies their implementation. Capability requirements are separate from controllable function arguments. Provider selection is resolved by the compiler, not necessarily a dynamically dispatched interface. Example adapted from documented syntax:

```blood
pub service Greeting default Greeting.Plain {
    fn message(name: str) -> str
}

pub layer Greeting.Plain: Greeting {
    fn message(name: str) -> str { "Hello $name" }
}

pub layer Greeting.Quiet: Greeting {
    fn message(name: str) -> str { name.clone() }
}

fn greet(name: str) -> str needs { Greeting } {
    Greeting.message(name)
}

test "replace greeting" {
    provide { Greeting.Quiet } {
        assert greet("Ada") == "Ada"
    }
}
```

`needs` takes a service or service bundle, not a function, ordinary value or layer. A root main may obtain an eligible service's default layer; tests provide services explicitly. A root that provides a service itself omits that service from its own needs. Helpers using host services must have authority via needs, including when providing them. Main/tests and certain local FFI exports can establish authority. `provide { std.sys.Host }` is root-only, lazily supplies necessary services (not Libc or Tasks). A bundle groups providers, e.g. `bundle Quiet = { std.sys.Clock.Fixed, Greeting.Quiet }`.

Provider construction topologically orders distinct dependencies and drops state in reverse order. Wrapping layers provide the service and also need an outer instance; wrappers stack in list order regardless of base position, last wrapper closest to the body. `layer S.Wrap: S needs { S } { ... .. }` forwards remaining public operations to its outer instance (single Blood-service target). `S = Layer` disambiguates; normally list the layer by itself. Missing/duplicate/cyclic providers are diagnostic errors. Layer constructors can take view or move state, but not capture exclusive borrow, may bind initialization steps and fail; layer operation failures must be a subset of the declared service operation's failures. Stateful cleanup rules include direct non-generic defer/errdefer calls without nested arguments; some Shared/Mutex state is automatically released but other linear handles require explicit cleanup. Verify advanced stateful layer forms against the compiler.

### 7.2 Typed recoverable errors
```blood
@derive(Copy, Show)
struct TooBig { n: u64 }

fn checked(n: u64) -> u64 fails { TooBig } {
    if n > 100 { fail TooBig { n } }
    n
}

fn otherwise(n: u64) -> u64 {
    (checked(n) ?? 100)
}

fn as_result(n: u64) -> Result<u64, TooBig> {
    try checked(n)
}

fn handle(n: u64) -> u64 {
    try { checked(n)? } catch {
        TooBig { .. } => 100
    }
}
```

`fails` lists discardable structured error types, not layers; tests infer error rows. An exception-like `fail` exits the current computation by a declared failure, and leading-dot variants infer the unique error type. `?` explicitly propagates failures; on ordinary Option/Result values it can instead return .None/.Err from a compatible enclosing function. `??` replaces a failure or .None with a default, right-associative. `try f()`/try-block without catch reifies a single error type as Result. `try { ... } catch { patterns }` handles failures; name enum variants, optionally union patterns across errors using | with compatible bindings. Every possible failure must be covered or repropagated using `_ => ?`. A final binder can be used as a concrete error only when one type remains; with multiple types it can be reraised but not inspected indiscriminately. Avoid silent catch-all defaults; lint warns about swallowed errors. Match/catch guards are pure and read-only.

### 7.3 Cleanup and traps
```blood
fn write_line(path: str, line: str) needs { std.sys.Fs } fails { std.sys.IoError } {
    let fd = std.sys.Fs.open(path, std.sys.OpenHow.Truncate)?
    defer std.sys.Fs.close_quiet(move fd)
    std.sys.Fs.write_all(fd, line)?
}
```

Deferred actions run LIFO on structured exits (fallthrough, return, fail, propagation, break, continue); **traps skip them**. Errdefer runs on failure only and cannot itself fail. A fallible deferred call may propagate on normal exit but cannot replace an already-unwinding failure. Beware returning linear resources if cleanup may fail and cancel transfer; handle cleanup locally. No jumping out of a deferred action.

A main returns () or u8 exit status; unhandled failure exits 1 (prints a generic failure); native binary trap exits 101. Traps are not recoverable via ordinary catch. Tests report failures/traps differently. Contracts, arithmetic, bounds, UTF-8 boundaries, invalid ownership at runtime, and explicit resource budgets can trap.

## 8. Text, byte arrays, storage and everyday APIs

Text uses UTF-8 and byte-based slicing; substrings must land on UTF-8 boundaries. `"$x"` interpolates a Show value; use `"occurred at ${event.time}"` for an expression. `"$event.time"` interpolates only event followed by literal .time; `$$` escapes dollar. Push/format to construct strings, not +. `str.len()` counts bytes; use chars()/boundary helpers for code points.

`b"..."` is a fixed [u8; N] and can initialize owned Vec<u8>. Arrays/Vec auto-borrow as [T]; str and Bytes borrow as [u8]. Slice forms `d[a..b]`, `d[..2]`, `d[1..]`, `d[..]` are borrowed. Writable slice coercion from mutable array supported. No scalar index move. Bounds violations trap; use suitable get/get_view for safe lookup.

| Operation | Ownership/result |
| --- | --- |
| v[i], v.get_view(i) | borrow; indexing traps, get_view returns Option |
| v.get(i), m.get(k) | deep copy on hit, fail NotFound |
| v.get_cloned(i), m.get_cloned(k) | Option with owned clone |
| m.get_view(k), m.get_view_str(k) | optional view |
| v.slice(a,b) | owned Vec copy; use view_of()[a..b] to borrow |
| Bytes.from_vec(move v), b.into_vec() | transfer allocation |
| b.to_str(), b.to_str_range(a,b), std.text.from_utf8_slice(d) | validate UTF-8 and produce owned str; fail Malformed |
| Bytes.into_str(move b) | validate and reuse storage |
| std.text.from_utf8_lossy(d) | owned string, replacement for invalid bytes |
| std.bytes.validate_utf8(d) | validation without allocation |

Use std.bytes.Bytes for hot byte buffering: new/with_capacity/zeroed, resize, clear, view_of, view_range, slice_mut, push_byte/push_bytes/push_str; push_u64 means decimal text, push_u32_le etc. mean binary. with_capacity starts with len 0. Reuse capacity across iterations, .clear() does not release it. For a range scan, std.bytes.find_byte/find return absolute offset or range end. next_line(src, mut at) strips LF and one CR, preserving empty lines. cmp/common_prefix_len compare borrowed bytes.

Reader.new(src) is a borrowed Copy cursor, with u8(), u16/u32/u64_{le,be}(), take(n), skip(n), pos(), remaining(). take/skip return Option and do not advance on failure; zero at EOF is permitted. Writer appends bytes/integers/hex, returns a view or consuming into_vec. For framing reserve placeholder bytes then put_u32_be(at, length), within existing length; consume(count) shifts a prefix out and invalidates saved offsets. bind.Pack uses canonical unsigned varints and ZigZag for signed ints, not signed LEB128; binfmt handles LEB128.

Selected std patterns (verify signatures against installed version):
- Vec<T>: [], Vec.new<T>(), with_capacity<T>(n), push(move x), pop() fails NotFound, sort(), sort_by(callback), retain, map/filter/fold; no conventional Vec.iter().
- Map/Set: Eq+Hash keys, insertion/removal APIs, keys_view()/values_view()/for_each. Map removal may reorder, shift_remove preserves order; OrderedMap preserves order by default. Map.get and lookup clone. SecureMap for hostile keys (ordinary map hashes unseeded).
- Option/Result: .is_some/.is_none/.is_ok/.is_err; consuming unwrap_or(move fallback), map and .ok()/.err().
- std.num: parse_u64/parse_i64 fail Malformed and Overflow; parse_f64 fails Malformed; min/max/clamp; conversions.
- std.text: join, show, trim (owned), split/lines (owned), find (NotFound), split_views (borrowed).
- std.json: @derive(std.Json); encode/decode fail as applicable; Cursor walks bytes, raw string views zero-copy, unescaped string owned; pretty formatting/encoding.
- std.path: join, normalize, relative; parent may fail NotFound; OsPath for raw filesystem names. Use cli.RawOperand for non-UTF8 argv.
- std.sys.Fs: read_text (IoError/Malformed), read, write, write_text helper, list, exists, open/close, read_into appends. Stdio.write_out([u8]) writes without adding newline; eprintln, read_in(mut Bytes) returns count (0 = EOF), read_all_bytes(cap) fails if cap exceeded. std.os.args() needs Env; first element is first argument, not executable. Prefer std.sys over raw Libc.

## 9. Structured concurrency

Needs `std.tasks.Tasks`; root provides `std.tasks.PoolTasks` (threads; width 1 and inline on Wasm). `Tasks.Deterministic` + SimClock is intended for VM tests with deterministic fibers and virtual time. On native deterministic execution forks run inline, so race order can differ; native SimClock remains zero and skips sleeps.

- `scope { ... }` joins on exit; optional `scope(max_concurrency = N)` constrains concurrent work.
- `fork { expr }` returns linear Task<T,E>. Task.join(move t) returns Result; join_ok for infallible task; cancel(move t) consumes handle, scope still joins.
- `all { a(), b() }` joins successes; a failure cancels/joins siblings and propagates.
- `race { ... }` selects first result (not necessarily success), cancels and joins others. race_ok selects first success or returns first error.
- `with_timeout(d) { ... }` cancels/joins and fails Timeout; nonpositive duration immediately times out. Blocked work may require concurrent Tasks.
- scope_token, CancelSource/CancelToken allow cancellation. Cancellation wakes sleep, token waits, channel recv/send, WaitFlag waits and some wait_any calls, but not every semaphore/latch/foreign blocking call. Never assume arbitrary C I/O interruptible.
- par_map preserves ordering; par_for visits all; par_map_dynamic work-steals; par_for_chunks_mut gives disjoint mutable slices, zero chunk length traps and cancellation does not skip chunks. Worker access restricted to shareable services/state.

Synchronization:
- Atomic<T> inline Portable/Shareable integer/bool; load/store/fetch_add/compare_exchange with explicit Relaxed, Acquire, Release, AcqRel, SeqCst.
- Mutex<T> linear inline lock; with { mut v => ... } unlocks even on recoverable failure; poison/reentry trap; into_inner consumes. Shared<T> linear atomic-RC, share inside a fork, with/with_mutex/try_with_mutex; release variants by payload type. Use release_with or release_mutex_with for linear payload. try_unwrap_mutex returns handle if not unique.
- Channel<T> linear MPMC FIFO, T: ?Discard + Portable. cap=0 unbounded. try_send returns item on Full/Closed; try_recv indicates Empty/Closed. send/recv block, cancellation wakes as closed. close borrows handle and wakes waiters; release/close_drain/into_vec consumes. Sink producer handles can share; last release closes. Close inputs before join and bounded outputs before joining blocked senders.
- WaitFlag signals independently of file descriptors; close consumes. Prefer actual cancellation/timeouts over assuming OS-thread preemption.

## 10. Testing, verification and diagnostics

```blood
test "all doubles are even" (seed: u64, mut tape: std.Tape) {
    let n = tape.pick(1000)
    assert (n * 2) % 2 == 0
}

test "filesystem fake" {
    provide { std.sys.MemFs } {
        std.sys.write_text("name.txt", "Ada")?
        assert std.sys.Fs.read_text("name.txt")? == "Ada"
    }
}
```

Test blocks are roots that infer failures and can wire fakes explicitly. assert records outcomes in tests / helpers needing std.test.Asserts, otherwise traps. dbg(expr) returns its operand and prints on native; removed in release, no-op Wasm, forbidden in external packages. Use std.Log for library logging.

Seeded tests use seed values 0..7 by default. Tape (VM) supplies generated draws and shrinking; native tape/replay differs. Test isolation: MemFs, Clock.Fixed/Test, Env.Test, Stdio.Capture/Null/BrokenPipe/Full, Random.Fixed, Fs.Empty. TempDir is linear, Fs/Env-dependent; close with defer or keep to transfer path. Test controls configure stateful fakes.

`blood test` selects by name, paths or symbols, with incrementality and reachability. Tests beside file go in *_tests.blood (also *_spec, tests.blood, inline). Useful flags: -k, --list, --all-reaching, --engine vm/native, --seed, --seeds START:COUNT, --fuzz N or Ns, --replay bt1_..., --trace TEST/TOKEN, --show-output, --slowest, --last, --failed, --release/--dev/--guard. VM required for fiber behavior and shrinking tape cases. The installed v0.0.19 auto-selects an engine when none is requested; an explicit --engine vm refused the MemFs test (host effects require native execution). Use the default engine selection for mixed suites. --update may change sources; no matching tests exits 2. A passing selected test does not imply all code checks.

pkg/verify offers property/check/compare with generated tape values and shrinking; tape.draw<T>(), pick(), uint_span(), vec(). Model<S,A> implements init/actions/step (Option state)/check. `verify.spec<M,S,A>(model)` binds the model; explore/liveness/conform/linearizable and try_* variants; simulate/simulate_with without model. Proof verdicts Proved, Bounded, Sampled, Violated, Unknown. Distinguish actual exhaustive proof from sampling/bounds. Some drivers assert acceptable verdict internally; try_* and simulation/campaign variants require explicit check (assert_ok/assert_proved); no valid trial is Unknown. Replay/regress and mutation checking available.

### Diagnostic quick index
| Diagnostic | Review |
| --- | --- |
| untyped_literal | Supply numeric type in an expected slot or suffix |
| unbound_name / dot_call | Check spelling, prelude/qualifier and enum value syntax |
| syntax_error | Current syntax, // comments, parenthesize trailing-block calls in headers |
| loop_arity_mismatch / infinite_loop_without_type | All loop state values; ensure break/return |
| moved_read_param / cannot_mutate_immutable_borrow | Respect borrow mode, clone, mut, or move |
| use_after_move / mut_place_empty | Reinitialize moved value or restore borrowed place |
| live_view / call_aliases / aliased_call_arguments | Shorten loan or separate places/calls |
| move_from_index | take/replace or clone instead |
| view_escapes / region_escape_return | Return owner or view tied to valid input |
| layer_captures_borrow / second_class_closure | No mut state capture; inline callback |
| linear_not_consumed | Explicit consume, defer or return each resource |
| unhandled_failure / invalid_error_type | Catch or declare failure; discardable error |
| service_wiring / missing_provider / ambiguous_provider / provider_cycle | Add authority/layer, remove duplicates/cycles |
| unreachable_catch_arm / invalid_pattern_guard | Arm must be possible; guard pure read-only |
| callee_facts | Often cascading: fix first real diagnostic |
| no_project / frozen needs an accepted head | Run within package/workspace; check before frozen |

Runtime traps include integer_overflow, division_by_zero, shift_out_of_bounds, bounds_check, utf8_boundary, assertion_failed, requires_violation, ensures_violation, misuse of owned memory, and budget exhaustion.

## 11. Packages, capability ceilings and build model

Minimal project:
```blood
Package {
    name: "hello"
    version: "0.1.0"
    entry: "hello.main"
}
```

Workspace manifest: `Workspace { members: ["app", "pkg/*"] }`; pkg/* one level, pkg/** recursive. Only package name / workspace members required. Name up to 128 ASCII letters/digits/_/-/., dotted parts begin letter or _. Package folder matches namespace by convention; nested package manifests normally signal capability/FFI/optional-dependency boundaries.

Dependency examples:
```blood
Package {
    name: "app"
    entry: "app.main"
    deps: [
        Dep { name: "csv", source: .Blood }
        Dep { name: "shared", source: .Path { path: "../shared" } }
    ]
    test_deps: [Dep { name: "verify", source: .Blood }]
}
```

Sources: .Blood selects compiler's matching release tag, .Path workspace relative path, .Git { url, tag|branch|rev, path? }; omitted source resolves workspace member. package.lock pins contents. External dependencies get no host capabilities by default. Direct Dep.caps grants required access; transitive deps require root Grant { via: ["dep","transitive"], caps: [...] }. Do not grant directly listed deps redundantly. Workspace/member capability ceilings combine; tests add test_caps. Omitted own caps is inferred; explicit [] is none. Capability vocabulary: Fs, Net, Process, Env, Stdio, Tty, Clock, Random, Db, Scheduler. Grants live at root only; fetched package grants and test dependencies have no authority in consumer. FFI separately gated.

Manifest also supports src, trust, batches, unloaded, toolchain; workspace supports grants/toolchain, default currently ineffective. Conventional test files excluded from builds unless explicit batches alter grouping; Batch { name: "tests", marks: [.Test,.Leaf], include: ..., exclude: ... }. First matching batch claims file; paths relative to workspace root (otherwise package), * in these patterns includes subfolders.

CLI: blood pkg add csv / github:owner/repo@tag / ../local; remove, update, lock, fetch, why, info. Add supports --test, --caps, --allow-ffi, --allow-callback, --path, --name, --hash, --offline, --dry-run as appropriate. No central registry; publish Git tag. A source build on dev may retain release version despite std drift; use exact commit and package subpath in .Git for corresponding dependencies and re-lock. toolchain: "X.Y.Z" in root manifest pins compiler with automatic dispatch/download; BLOOD_TOOLCHAIN=local bypasses, BLOOD_TOOLCHAIN_AUTO=0 or BLOOD_OFFLINE=1 disables automatic installs. Refresh .Blood deps after compiler changes.

First-party ecosystem (check catalog before writing a replacement): sql/bsqlite/pg/kv/redis, http/grpc/jsonrpc/quic/tls, csv/toml/yaml/xml/cbor/msgpack/proto/json (std), zip/tar/xz/lz4/snappy/brotli and std.compress, regex/fuzzy/diff/syntax, math/blas/decimal/rational/uint/graph, ui/tui/terminal/vt, image/audio/color/gpu/motion, verify/abi/binfmt/watch/metrics/otel. Many are explicitly early. Crypto/TLS unaudited.

## 12. FFI, ABI and targets

Local FFI authority requires `ffi: Ffi { symbols: [...] }` (exact names or trailing wildcard; @indirect explicitly listed). Libc alone needs Ffi {}; external direct/transitive FFI requires allow_ffi in Dep/root Grant and named allow_callbacks. Link configuration per common/macos/linux/windows includes sources, include dirs, flags, libs, lib dirs and frameworks. Prefer language services to raw C when possible.

Imported C:
```blood
extern service CApi {
    fn magnitude(x: i32) -> i32 = "abs"
}
```

ABI mapping: [T] / mut [T] -> pointer + size_t, @ptr -> pointer only (Option nullable). Flat @repr(C) structs: read -> const pointer, mut -> writable pointer, move -> by value; return by value. @repr(transparent) by value unless mut. std.ffi.CStr for NUL-terminated char*: c"..." static; arena from_str/from_bytes rejects embedded NUL. A function annotated fails { std.os.Errno } can map negative C result to errno. Ptr/MutPtr operations require std.Unsafe with local FFI authority; raw/null/is_null don't. CSize converts to/from u64.

Exports use @export("symbol") pub fn; non-generic, no fails, needs restricted to eligible extern services. Local needs-free export may provide layers under its package ceiling. Slice ABI input null+0 is empty, null+positive traps; mut slices disjoint; no slice return. Use Ptr plus out length or packed integer. Null CStr traps; use Option when nullable. Only signal_safe @c_fn eligible as signal handler. Native lib entry may return zero on trap; check blood_last_trap_code() on same thread immediately. @repr(C) union shares offset zero; tagged enum @repr(C,uN|iN). abi.C derive generates header declarations, bind.Pack generates pack/unpack (see bytes). Objective-C selectors/classes, transparent private raw handle, and @objc_block once/repeatable use additional FFI/linear cleanup requirements; consult ffi card before authoring.

`blood build PKG --emit cdylib --emit-header out.h -o libfoo.so`; staticlib for supported Apple and Linux targets, dylib for hot reload with state-type and export-rt host. Header roots exported symbols and declares runtime entry API; use --rt-prefix to rename. Native x86-64 requires glibc 2.27+ and compatible CPU, Clang >=16; Mac arm64 with Xcode CLT; Windows experimental; BLOOD_CPU=generic targets older CPUs. Cross-platform details: docs/targets.md.

Wasm: wasm32-wasip1 for WASI, wasm32-unknown-unknown freestanding; --emit cdylib / --export-memory for browser embedding. WASI guide documents Stdio only. Single thread, SIMD128 on by default (BLOOD_CPU=-mno-simd128 off), wasm-ld separately required ($BLOOD_WASM_LD). Wasm externs use explicit FFI symbols/link allow-undefined; no native pthread/rpath flags. JS u32 results unsigned-normalize, u64 BigInt; memory.grow invalidates JS views. blood_alloc(n,16), blood_free(p,n), call __wasm_call_ctors once if present. Treat ABI as target-specific; never extrapolate native struct sizes to Wasm.

## 13. Performance and implementation-level annotations

- Measure comparable builds on same machine; interleave runs, keep observable output constant. Native optimized mode retains overflow checks.
- `blood profile ENTRY --lines`, --callers, --fn PAT --asm, --alloc, --heap-live, --static, --prove, --profdata; --save TAG / --compare TAG; --against CMD paired runs. --self-profile(-json/-trace) diagnoses compiler pipeline rather than target.
- Public bench_* functions accept exactly mut b: std.perf.Bencher, return u64, no needs/fails/requires/type parameters; use while b.step(), black_box for observability. blood bench -k/--samples/--hw/--save/--compare.
- @budget(max_steps: N,max_heap_allocs: N,max_buffer_copies: N) sets resource limits; in const violations fail compilation, in functions trap at violating event. Prevents inlining; put budget on test wrapper, not hot kernel.
- @inline (hint), @inline(always), @inline(never), @cold. Do not combine inline/cold on same function. @align(128) or CachePadded for independently modified atomics. @derive(std.SoA) creates per-field storage and view/ref APIs.
- SIMD std.simd load_slice/store_slice. x86-v3 prefer suitable widths, check pdep/pext costs on Zen 1/2. Avoid unnecessary allocation: get_view/index, reuse capacity, move large buffers, append runs of bytes, use Bytes.write_spare, cache slice of text before repeated byte indexing. Do not repeatedly Vec.remove(0); VecDeque/cursor/reverse-pop. Avoid repeated scans in loops; map/set and sort once.
- Runtime controls: BLOOD_THREADS affects PoolTasks, BLOOD_JOBS compiler workers, BLOOD_OBJ_CACHE=0 disables object cache. Build options LTO thin, optimization levels, PGO generate/use; measure after changes.
- OS: Poll maps to epoll/kqueue/WSAPoll; Uring may return None, fall back; connect_start nonblocking; mmap read-only file requires no concurrent writes, use shm variant for externally changing memory. Stable sync strongest available, Ordered not equivalent on macOS. Capabilities snapshot requires std.sys.Caps (not Host).

## 14. UI is a library, not language syntax

pkg/ui native + iOS/Wasm hosts; pkg/tui terminal UI over pkg/terminal, shared ui.tokens. For desktop use ui.app.run (single window) / Runner (multiple). A state S, Msg enum, draw(S, mut View<Msg>), update(mut S, move Msg, mut Cmds<Msg>) provide app logic. Use inline callbacks if needs operations appear (callback types cannot express needs). Manual/mobile/browser loops use ui.App with dispatch and invalidation.

Scoped trailing block builder:
```blood
v.col("settings", ui.Box { gap: 8.0 }) { mut v =>
    ui.kit.switch(mut v, "enabled", "Enabled", s.enabled, .Toggle, .Dark)
}
```

Keys preserve identity; groups col/row/stack/scroll/grid/list; leaves text/button/field/editor/image/canvas/rect, event messages on click/key. Box layout separate from Style visuals; use with_* or record update and intern StyleId per frame. Box.pad overrides Style.pad. Use immediate defer end(move g) only within primitive builders, not manual open/end at ordinary call sites. Cmds schedules/send/focus/animate/quit. FieldSpec and TextField handle editing, SharedDocument for multiline. Tests use FakeShell, Window.headless, OutlineText and warm before allocation checks. Desktop needs appropriate ui/ui.app deps, FFI permissions and callback allowlist; platform prerequisites in upstream README. APIs drift: README older callback returns Cmds, guide uses mut Cmds and unit, prefer installed signatures.

TUI uses retained frame, integer-cell layout, dedicated Runtime/TestApp. Builder groups col/row/box/scroll/overlay/rich and keyed/indexed; stateful leaves require keys. Always use text_untrusted for untrusted strings; terminal.sanitize and has_term_hazard available. Runtime loop polls/decodes/routes, draws repeatably, renders and flushes; VList virtualizes variable-height content, visible_range supplies first/end and offset. terminal.Screen presents byte diff, keys_from_start before read and read_event until None; respect wait_deadline. Consult guide for exact signatures rather than guessing.

## 15. Idiom and API vocabulary

Choose data types that make invalid states unrepresentable (e.g. Door enum rather than contradictory open/locked bools). Prefer explicit pub/priv and short namespace-qualified names over repeating path terms. Use pure guards, exhaustive matches with explicit variants, views instead of clones, and meaningful errors.

Naming contracts (conventions, not hard grammar):
- as_* views/alternate interpretation (as_str may still own; as_str_view borrows); to_* returns an owner, into_* consumes/reuses storage, from_* constructs/validates, *_into writes caller-supplied destination.
- get fails and clones; get_view returns optional borrow, get_cloned optional owner. try_* reserved for nonblocking attempts in new APIs, not ordinary validation which uses fails. Consuming failed conversion must dispose ownership or return input.
- sort mutates; trim is an owned-copy exception. with_* config returns new Self; Copy receiver borrowed, owning receiver consumed. take empties slot, pop shortens, remove stable shifting vs swap_remove fast unordered. close typically consumes (channel close is exception), builders finish.
- Error typed recoverable failure, Options per-call, Config long-lived, Context per-request. Ambient services in needs, not opaque context. Service.Live or .Memory etc.; Owner.Companion for closely related types.
- Prefer len(), no stutter, data before encoding format suffix (load_u32_le), package/folder names consistent. DSL builder first, options next, callback last. Tuned kernel files document Kernel, Reference (scalar implementation path#symbol), and Test (exact equivalence test title).

## 16. Agent workflow: consult and validate, don't invent

Installed setup (already done in this workspace):
```sh
export PATH="$HOME/.blood/bin:$PATH"
cd hello
blood --version
blood test
blood run
```

Clang 19 and ld.lld were locally installed via Debian packages and placed on PATH through ~/.local/bin. The actual hello project passed check, native test and run, printing "hello from hello".

- `blood guide`, `blood guide list`, `blood guide std`, `blood guide <topic>` work offline and outside project. Use installed guide for release discrepancies.
- `blood map --sig 'std.text.*'`, `blood map --sig std/FILE.blood`, `blood show --docs SYMBOL`, `blood show --sig/--callers/--expanded SYMBOL`: discover exact API before writing a guess. Workspace/deps become visible in map after manifests are resolved.
- Within project, edit then `blood test` for inner loop (selected reachable code only). Finish with `blood check`, `blood lint`, and `blood build` or `blood run` for executables. `blood --json check` gives ok + sorted diagnostics. Store auto-syncs disk unless frozen; --db or BLOOD_DB chooses store. Do not edit .blood store directly. --frozen requires accepted head.
- `blood new [PATH] [--lib|--workspace]`, `blood run [ENTRY|FILE.blood] [-- ARGS]`, `blood build [ENTRY] -o ...`, `blood pkg ...`, `blood toolchain list/use/install/default`. Inspect verb --help for actual flags.
- Maintain matching compiler/precompiled std store. BLOOD_STD_STORE overrides location (0 disables), BLOOD_PKG_CACHE controls cache, BLOOD_TOOLCHAIN_REPO/BLOOD_PKG_OFFICIAL_REPO control sources. Source build may require explicit pinned revision for dependencies.
- Treat old examples and docs as hints, not compiler verdicts. The guides are short cards and not a comprehensive specification. In particular trait declaration/impl grammar, advanced generic/effect polymorphism, exact inference and region calculus, full repr/ABI rules, compiler store semantics, complete attribute grammar, and parser precedence edge cases require source/compiler evidence. Do not infer Rust rules by analogy.

## 17. Provenance and confidence

All 13 linked cards were read, plus the root README, guide index, included package catalog and repository agent skill/extended language reference. The document reorganizes their claims as language rules, implementation details, conventions and library notes; its compact grammar and semantic framing are my reconstruction. Examples marked as illustrative are not standalone programs. The declaration, numeric/loop, pattern, ownership, callback-signature, greeting-service, failure, cleanup and test examples were checked together in an isolated probe package against v0.0.19; five tests passed with automatic engine selection. Other snippets and semantic edge cases are not exhaustively compiler-tested. For repository-specific discrepancies (especially dev vs released v0.0.19), prefer executable probes and inspect compiler sources.

Source inventory (Git blob SHA, not commit SHA; URLs are moving branch references):

| Source | Blob SHA |
| --- | --- |
| [README.md](https://github.com/anomalyco/blood/blob/dev/README.md) | `de69d5fb35fa651b49498ae391d20e1782672373` |
| [docs/guide/README.md](https://github.com/anomalyco/blood/blob/dev/docs/guide/README.md) | `349f9906c5839ebf49d8d3aec0cbb010d0252e22` |
| [docs/guide/language.md](https://github.com/anomalyco/blood/blob/dev/docs/guide/language.md) | `2eb75ab0fcff30a63858ae2bfd5ed10e842e066b` |
| [docs/guide/ownership.md](https://github.com/anomalyco/blood/blob/dev/docs/guide/ownership.md) | `03b1a7795f5ea136fcafb799a7737ef100031445` |
| [docs/guide/effects.md](https://github.com/anomalyco/blood/blob/dev/docs/guide/effects.md) | `fb03d6db3fdda2e197fd86713e20b8d1b3f777a3` |
| [docs/guide/bytes.md](https://github.com/anomalyco/blood/blob/dev/docs/guide/bytes.md) | `2b81d742211652c2e92ff363a4325c5a8488246d` |
| [docs/guide/packages.md](https://github.com/anomalyco/blood/blob/dev/docs/guide/packages.md) | `21cf4677cae96271625579b2ef1856b313da6e5c` |
| [docs/guide/concurrency.md](https://github.com/anomalyco/blood/blob/dev/docs/guide/concurrency.md) | `f8023dd9530165a7590319c80b7d74299d2adf01` |
| [docs/guide/testing.md](https://github.com/anomalyco/blood/blob/dev/docs/guide/testing.md) | `dd4322733e80d95c431c384fe96d4c372bd85882` |
| [docs/guide/ui.md](https://github.com/anomalyco/blood/blob/dev/docs/guide/ui.md) | `f7146450d7ffb01dd5b23c2eb097cd147c84bff1` |
| [docs/guide/perf.md](https://github.com/anomalyco/blood/blob/dev/docs/guide/perf.md) | `0342d0e682151a3b6c1f425817e220ed60ee3d0c` |
| [docs/guide/ffi.md](https://github.com/anomalyco/blood/blob/dev/docs/guide/ffi.md) | `73aee984615b14c79a93a18ae476eda538784661` |
| [docs/guide/style.md](https://github.com/anomalyco/blood/blob/dev/docs/guide/style.md) | `1f77cfee4411152d4375681d2d39e104163cc5c6` |
| [docs/guide/naming.md](https://github.com/anomalyco/blood/blob/dev/docs/guide/naming.md) | `6a00be150ad3e3597f4d4c35ee32b6734b1c80fc` |
| [docs/guide/traps.md](https://github.com/anomalyco/blood/blob/dev/docs/guide/traps.md) | `1caa39621b87dce6ba4b71a57b8cb5767751ddee` |
| [pkg/README.md](https://github.com/anomalyco/blood/blob/dev/pkg/README.md) | `d99f1ba35d4f9fa7a4321f156564a5394b2961ba` |
| [skills/blood/SKILL.md](https://github.com/anomalyco/blood/blob/dev/skills/blood/SKILL.md) | `1636fdf4fb71b8b00e27f03f9a82158f09066cc2` |
| [skills/blood/references/language.md](https://github.com/anomalyco/blood/blob/dev/skills/blood/references/language.md) | `e42948c52d6c69e4e8b7b9053a7161e924b77cd2` |
