"""R native serialization of a single named collection, with optional qs2 IO."""

R = r'''
base::local({
    params <- jsonlite::fromJSON(PARAMETERS_JSON, simplifyVector = FALSE)
    fail <- function(message) stop(structure(list(message = message, call = NULL),
        class = c("jcli_migration_unsupported", "error", "condition")))
    kernel_binding <- function(name) {
        if (name != ".pbd_env" || !("pbdZMQ" %in% loadedNamespaces()) ||
            !exists(name, .GlobalEnv, inherits = FALSE) || bindingIsActive(name, .GlobalEnv)) return(NULL)
        value <- get(name, .GlobalEnv, inherits = FALSE)
        if (is.environment(value)) {
            frame <- parent.env(value)
            if (!identical(frame, emptyenv()) &&
                identical(parent.env(frame), asNamespace("pbdZMQ")) &&
                exists("envir", frame, inherits = FALSE) && !bindingIsActive("envir", frame) &&
                identical(get("envir", frame, inherits = FALSE), .GlobalEnv) &&
                identical(sort(ls(value, all.names = TRUE)),
                    c("ZMQ.MC", "ZMQ.PO", "ZMQ.SO", "ZMQ.SR", "ZMQ.ST"))) return("runtime")
        }
        "conflict"
    }
    inspect_graph <- function(objects) {
        seen <- list()
        visit <- function(x, path = "object") {
            if (nchar(path) > 1500L) fail(paste("Object graph too deeply nested:", path))
            kind <- typeof(x)
            if (kind %in% c("externalptr", "weakref") || inherits(x, "connection"))
                fail(paste("Nonportable resource at", path, ":", paste(class(x), collapse = "/"), kind))
            if (is.environment(x)) {
                if (identical(x, .GlobalEnv) || identical(x, baseenv()) ||
                    identical(x, emptyenv()) || isNamespace(x) ||
                    startsWith(environmentName(x), "package:")) return(invisible(NULL))
                if (any(vapply(seen, function(item) identical(item, x), logical(1))))
                    return(invisible(NULL))
                seen[[length(seen) + 1L]] <<- x
                for (name in ls(x, all.names = TRUE)) {
                    if (bindingIsActive(name, x)) fail(paste("Active binding:", name))
                    visit(get(name, x, inherits = FALSE), paste0(path, "$", name))
                }
                visit(parent.env(x), paste0(path, "::<parent>"))
            } else if (is.function(x) && kind == "closure") {
                visit(environment(x), paste0(path, "::<closure>"))
                visit(formals(x), paste0(path, "::<formals>"))
            } else if (is.list(x) || is.pairlist(x) || is.expression(x)) {
                # Ignore overloaded [[ methods (e.g. package_version returns
                # another package_version) while inspecting raw object storage.
                for (i in seq_along(x)) if (!identical(.subset2(x, i), quote(expr=)))
                    visit(.subset2(x, i), paste0(path, "[[", i, "]]"))
            }
            attributes <- attributes(x)
            if (!is.null(attributes)) for (name in names(attributes)) {
                # methods' class-definition versionKey is a cache identity,
                # intentionally serialized as a null pointer by native R IO.
                if (name == "versionKey" && methods::is(x, "classRepresentation")) next
                visit(attributes[[name]], paste0(path, "@", name))
            }
            invisible(NULL)
        }
        for (i in seq_along(objects)) visit(objects[[i]])
    }
    inspect_namespace <- function() {
        selected <- if (is.null(params$names)) ls(.GlobalEnv, all.names = TRUE) else unique(unlist(params$names))
        if (is.null(params$names)) selected <- selected[!vapply(selected,
            function(name) identical(kernel_binding(name), "runtime"), logical(1))]
        unsupported <- list()
        objects <- list()
        for (name in selected) {
            reason <- tryCatch({
                if (!exists(name, .GlobalEnv, inherits = FALSE)) fail("Variable not found")
                if (bindingIsActive(name, .GlobalEnv)) fail("Active binding is not evaluated")
                if (!is.null(kernel_binding(name)))
                    fail("Kernel-reserved binding; move user data to a different variable name")
                object <- get(name, .GlobalEnv, inherits = FALSE)
                inspect_graph(list(object))
                objects[name] <- list(object)
                NULL
            }, error = function(e) conditionMessage(e))
            if (!is.null(reason)) unsupported[[length(unsupported) + 1L]] <- list(name = name, reason = reason)
        }
        list(objects = objects, report = list(names = as.list(selected), count = length(selected), unsupported = unsupported))
    }
    run <- function() {
        if (params$operation == "probe") {
            formats <- if (requireNamespace("qs2", quietly = TRUE)) c("r-qs2", "r-native") else "r-native"
            return(list(language = "r", formats = as.list(formats),
                runtime = list(version = as.character(getRversion()),
                               executable = file.path(R.home("bin"), "R"))))
        }
        if (params$operation %in% c("inspect", "export")) {
            inspection <- inspect_namespace()
            if (params$operation == "inspect") return(inspection$report)
            if (length(inspection$report$unsupported))
                fail(paste(vapply(inspection$report$unsupported,
                    function(item) paste0(item$name, ": ", item$reason), character(1)), collapse = "; "))
            path <- params$path
            if (file.exists(path)) stop("Checkpoint already exists: ", path)
            objects <- inspection$objects
            selected <- names(objects)
            packages <- sub("^package:", "", grep("^package:", search(), value = TRUE))
            attr(objects, "jcli_packages") <- setdiff(packages,
                c("base", "methods", "datasets", "utils", "grDevices", "graphics", "stats"))
            complete <- FALSE
            on.exit(if (!complete && file.exists(path)) unlink(path), add = TRUE)
            if (params$format == "r-qs2") qs2::qs_save(objects, path)
            else saveRDS(objects, path, compress = FALSE, version = 3L)
            complete <- TRUE
            return(list(format = params$format, names = as.list(selected), count = length(selected),
                        bytes = unname(file.info(path)$size)))
        }
        objects <- if (params$format == "r-qs2") qs2::qs_read(params$path) else readRDS(params$path)
        for (package in rev(attr(objects, "jcli_packages")))
            suppressPackageStartupMessages(library(package, character.only = TRUE))
        selected <- names(objects)
        if (!is.list(objects) || (length(objects) && (is.null(selected) || anyNA(selected) ||
            any(!nzchar(selected)) || anyDuplicated(selected)))) fail("Checkpoint must contain a named object list")
        inspect_graph(objects)
        for (name in selected) if (!is.null(kernel_binding(name)))
            fail(paste("Cannot overwrite destination kernel runtime binding:", name))
        for (name in selected) if (exists(name, .GlobalEnv, inherits = FALSE) &&
            (bindingIsActive(name, .GlobalEnv) || bindingIsLocked(name, .GlobalEnv)))
            fail(paste("Destination binding is active or locked:", name))
        for (name in selected) assign(name, objects[[name]], .GlobalEnv)
        list(names = as.list(selected), count = length(objects))
    }
    result <- tryCatch(run(),
        jcli_migration_unsupported = function(e) list(error = list(code = "MIGRATION_UNSUPPORTED", message = conditionMessage(e))),
        error = function(e) list(error = list(code = if (params$operation == "export") "EXPORT_FAILED" else "IMPORT_FAILED", message = conditionMessage(e))))
    IRdisplay::display_json(jsonlite::toJSON(result, auto_unbox = TRUE, null = "null", digits = NA))
}, envir = base::new.env(parent = base::baseenv()))
'''
