"""R namespace inspection, executed locally inside the existing kernel."""

# Parameters are passed as JSON, never interpolated as R expressions. Helpers
# live in base::local() so a query leaves no bindings in the user namespace.
QUERY = r'''
base::local({
    params <- jsonlite::fromJSON(PARAMETERS_JSON, simplifyVector = FALSE)
    fail <- function(code, message) {
        stop(structure(list(message = message, call = NULL, code = code),
                       class = c("jcli_query_error", "error", "condition")))
    }
    read_object <- function(name) {
        if (!exists(name, envir = .GlobalEnv, inherits = FALSE))
            fail("VARIABLE_NOT_FOUND", paste("Variable not found:", name))
        if (bindingIsActive(name, .GlobalEnv))
            fail("VARS_UNSUPPORTED", paste("Active binding is not evaluated:", name))
        get(name, envir = .GlobalEnv, inherits = FALSE)
    }
    preview <- function(x) {
        if (is.function(x)) return("<function>")
        if (is.environment(x)) return("<environment>")
        if (is.data.frame(x)) return(sprintf("<data.frame: %s rows x %s columns>", nrow(x), ncol(x)))
        if (is.atomic(x) && is.null(dim(x))) {
            values <- utils::head(unclass(x), 6L)
            attributes(values) <- NULL
            values <- substr(as.character(values), 1L, 80L)
            text <- paste(values, collapse = ", ")
            if (length(x) > 6L) text <- paste0(text, ", ...")
            return(substr(text, 1L, 200L))
        }
        sprintf("<%s: length %s>", typeof(x), length(x))
    }
    describe <- function(name, details = FALSE, object = NULL, resolved = FALSE) {
        if (!resolved && !details && bindingIsActive(name, .GlobalEnv))
            return(list(name = name, type = "active_binding",
                        value = "<active binding; not evaluated>", variables_reference = 0L))
        x <- if (resolved) object else read_object(name)
        result <- list(name = name, type = typeof(x), value = preview(x), variables_reference = 0L)
        if (details) {
            result$class <- as.list(class(x))
            result["dim"] <- list(if (is.null(dim(x))) NULL else as.list(dim(x)))
            result$length <- length(x)
            result$size_bytes <- as.numeric(utils::object.size(x))
        }
        result
    }
    select <- function(x, step) {
        key <- step$value
        if (step$kind == "slot") {
            if (!isS4(x) || !key %in% methods::slotNames(x))
                fail("VARS_UNSUPPORTED", paste("Slot not found:", key))
            return(methods::slot(x, key))
        }
        if (!is.list(x) || isS4(x))
            fail("VARS_UNSUPPORTED", "name/index paths require an ordinary R list or data.frame")
        x <- unclass(x)
        if (step$kind == "name") {
            matches <- which(names(x) == key)
            if (length(matches) != 1L)
                fail("VARS_UNSUPPORTED", "Name must identify exactly one element; use index for duplicate names")
            key <- matches[[1L]]
        }
        if (key > length(x)) fail("VARS_UNSUPPORTED", "Path index is out of bounds")
        x[[key]]
    }
    children <- function(x, start, limit) {
        if (isS4(x)) {
            keys <- methods::slotNames(x)
            total <- length(keys)
        } else if (is.list(x)) {
            keys <- names(x)
            total <- length(x)
        } else fail("VARS_UNSUPPORTED", "Children require an S4 object, list or data.frame")
        indices <- if (start > total) integer() else seq.int(start, min(total, start + limit - 1))
        items <- lapply(indices, function(i) {
            step <- if (isS4(x)) list(kind = "slot", value = keys[[i]]) else list(kind = "index", value = i)
            value <- select(x, step)
            item <- list(path = paste0(step$kind, ":", step$value), type = typeof(value),
                         class = as.list(class(value)), value = preview(value))
            if (!isS4(x) && !is.null(keys)) item$name <- keys[[i]]
            item
        })
        list(start = start, limit = limit, total = total, items = unname(items))
    }
    page <- function(x, start, limit) {
        if (!is.data.frame(x)) fail("VARS_UNSUPPORTED", "Row paging requires an R data.frame")
        # Unclass the outer frame to avoid subclass-specific [ semantics, e.g.
        # data.table. Columns retain their own classes and the original is untouched.
        columns <- unclass(x)
        supported <- function(column) {
            kind <- typeof(column)
            is.null(dim(column)) && kind %in% c("logical", "integer", "double", "character") &&
                (!is.object(column) || is.factor(column) || inherits(column, "Date") ||
                 inherits(column, "POSIXct"))
        }
        if (!all(vapply(columns, supported, logical(1))))
            fail("VARS_UNSUPPORTED", "Paging supports logical, integer, numeric, character, factor, Date and POSIXct columns; complex/list/custom columns are unsupported")
        total <- nrow(x)
        indices <- if (start > total) integer() else seq.int(start, min(total, start + limit - 1))
        column_info <- lapply(seq_along(columns), function(i)
            list(name = names(x)[[i]], class = as.list(class(columns[[i]])), type = typeof(columns[[i]])))
        values <- lapply(columns, function(column) {
            sliced <- column[indices]
            if (is.factor(column)) sliced <- as.character(sliced)
            if (inherits(column, "Date")) sliced <- format(sliced, "%Y-%m-%d")
            if (inherits(column, "POSIXct")) sliced <- format(sliced, "%Y-%m-%dT%H:%M:%OS6Z", tz = "UTC")
            if (inherits(column, "Date") || inherits(column, "POSIXct"))
                sliced[is.na(column[indices])] <- NA_character_
            lapply(seq_along(sliced), function(i) {
                value <- sliced[[i]]
                if (is.numeric(value) && is.nan(value)) return("NaN")
                if (is.na(value)) return(NULL)
                if (is.numeric(value) && is.infinite(value)) return(if (value > 0) "Inf" else "-Inf")
                value
            })
        })
        rows <- lapply(seq_along(indices), function(i) unname(lapply(values, function(column) column[[i]])))
        list(start = start, limit = limit, total_rows = total, columns = unname(column_info),
             row_names = as.list(row.names(x)[indices]), rows = unname(rows))
    }
    result <- tryCatch({
        if (is.null(params$name)) {
            names <- sort(ls(envir = .GlobalEnv, all.names = FALSE))
            list(variables = unname(lapply(names, function(name) describe(name))))
        } else {
            object <- read_object(params$name)
            for (step in params$path) object <- select(object, step)
            result <- describe(params$name, TRUE, object, TRUE)
            if (length(params$path))
                result$path <- lapply(params$path, function(step) paste0(step$kind, ":", step$value))
            if (isTRUE(params$children))
                result$children <- children(object, params$start, params$limit)
            else if (!is.null(params$start))
                result$page <- page(object, params$start, params$limit)
            result
        }
    }, jcli_query_error = function(e) list(error = list(code = e$code, message = conditionMessage(e))),
       error = function(e) list(error = list(code = "EXECUTION_ERROR", message = conditionMessage(e))))
    IRdisplay::display_json(jsonlite::toJSON(result, auto_unbox = TRUE, null = "null", na = "null", digits = NA))
}, envir = base::new.env(parent = base::baseenv()))
'''
