# Working with procedural macros

### Low-level syntax

A low-level transformer takes one syntax object and returns the syntax to
expand in its place. `unwrap-syntax` exposes a pair, vector, or literal and
preserves identifiers inside it. `(syntax template)`, abbreviated
`#'template`, gives template identifiers the bindings visible where the
template was written.

```scheme
(import (scheme base) (srfi 211 low-level))

(define-syntax singleton
  (lambda (form)
    (list #'list (cadr (unwrap-syntax form)))))

(let ((list #f) (x 42)) (singleton x))  ; => (42)
```

### Identifier syntax

`identifier-syntax` makes a keyword that stands for an expression wherever
it's written alone. With two clauses it also says what `set!` of it does,
and matches the assigned form against a pattern:

```scheme
(import (scheme base) (srfi 211 identifier-syntax))

(define cell (vector 1))
(define-syntax count
  (identifier-syntax
    (_ (vector-ref cell 0))
    ((set! _ value) (vector-set! cell 0 value))))
(set! count (+ count 1))
count  ; => 2
```

Where it heads a form, `(count 1 2)` is `((vector-ref cell 0) 1 2)`. A
keyword with one clause can't be assigned. The `set!` in the second clause
has to be the one of `(scheme base)`, under whatever name it's imported.

### Explicit renaming

`er-macro-transformer` is a procedure that makes a transformer from a
procedure `(lambda (form rename compare) ...)`. `rename` gives a symbol, or
every symbol in a form, the meaning it has where the macro is defined, and
`compare` tells whether two identifiers mean the same.

A syntax definition accepts `syntax-rules`, `identifier-syntax`, or an
expression that yields a transformation procedure or transformer object. The expression is evaluated while the program is compiled, so a
procedure can make transformers and one transformer can serve several
keywords:

```scheme
(import (scheme base) (srfi 211 explicit-renaming))

(define (constant value)
  (er-macro-transformer
    (lambda (form rename compare) `(,(rename 'quote) ,value))))
(define-syntax seven (constant 7))
(seven)  ; => 7
```

### Creating a name in the caller's scope

`(construct-identifier identifier symbol)` of `(srfi 211 low-level)`
returns the identifier that `symbol` would be if it were written where
`identifier` was. Make a name with it from an identifier of the form, and
the name belongs to whoever wrote that identifier:

```scheme
(import (scheme base) (scheme cxr)
        (srfi 211 explicit-renaming)
        (only (srfi 211 low-level) identifier->symbol construct-identifier))

(define-syntax define-getter
  (er-macro-transformer
    (lambda (form rename compare)
      (let* ((name (cadr form))
             (text (symbol->string (identifier->symbol name)))
             (getter (string->symbol (string-append "get-" text))))
        `(,(rename 'define) (,(construct-identifier name getter))
          ,(caddr form))))))
(define-getter width 80)
(get-width)  ; => 80
```

With the symbol `getter` in the result instead, the name would belong to
whoever wrote the keyword `define-getter`. That is the same program when
the macro is used as above, and a different one when a template of
another macro writes `(define-getter name value)` with a `name` that its
own user gave it: then the symbol is a name of the template's, which its
user can't see, and `construct-identifier` makes the user's.

### Finding the module of a declaration

Ocotillo provides `(declaration-module)` for defining macros. Call it while
the ER transformer runs, where its expansion will introduce the definition.
It returns the module name as a string at module level (including inside a
top-level `begin`), or `#f` in a procedure or local `let` body. Calling it
outside an active ER transformer is an error.

```scheme
(import (scheme base) (scheme cxr) (srfi 211 explicit-renaming)
        (only ocotillo.lang.core declaration-module))

(define-syntax define-owner
  (er-macro-transformer
    (lambda (form rename compare)
      (list (rename 'define) (cadr form) (declaration-module)))))

(begin (define-owner count))
count                             ; => "__main__" in the main program
(let () (define-owner count) count) ; => #f
```

If `(library-a)` exports `define-owner` and `(library-b)` uses it, the
string names the module implementing `(library-b)`. The expander supplies
the invocation context directly. Module names compare equal with `equal?`
across evaluations under the same name, including fresh sessions named
`__main__`. If a macro generates a new lexical body around a definition,
invoke the querying macro inside that body to observe its scope.

### Variable transformers

`make-variable-transformer` accepts a low-level transformation procedure or
an explicit-renaming transformer and enables assignment to its keyword.
`(set! keyword value)` is then a use of the macro, whose procedure gets the
whole `set!` form. The transformer it was given is left as it was.

```scheme
(import (scheme base) (scheme cxr)
        (srfi 211 explicit-renaming) (srfi 211 variable-transformer))

(define cell (vector 1))
(define-syntax place
  (make-variable-transformer
    (er-macro-transformer
      (lambda (form rename compare)
        (cond ((identifier? form) `(,(rename 'vector-ref) cell 0))
              ((compare (car form) (rename 'set!))
               `(,(rename 'vector-set!) cell 0 ,(caddr form)))
              (else `((,(rename 'vector-ref) cell 0) ,@(cdr form))))))))
(set! place 5)
place  ; => 5
```

A keyword whose transformer isn't a variable transformer can't be assigned:
`(set! when 1)` is a syntax error.
