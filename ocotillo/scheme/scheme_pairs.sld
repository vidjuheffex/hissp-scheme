;; The pair, list, and vector runtime under its flat module name, for Python
;; code that imports it from `scheme_pairs`. It's implemented in
;; `ocotillo/runtime/pairs.py`.

(import (only ocotillo.runtime.pairs
              Pair
              cons
              pair_q
              null_q
              car
              cdr
              set_car_bang
              set_cdr_bang
              scheme_list
              list_to_py
              list_star
              py_to_list
              scheme_length
              list_ref
              scheme_append
              reverse
              vector_q
              make_vector
              scheme_vector
              vector_length
              vector_ref
              vector_set_bang
              vector_to_list
              list_to_vector
              vector_to_string
              string_to_vector
              vector_copy
              vector_copy_bang
              vector_append
              vector_fill_bang))
