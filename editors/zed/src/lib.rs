// The Zed extension of hydrosandbox: it tells Zed how to start the language server `hs lsp`
// for the Python files of a project that names "hs-lsp" in its settings.
use std::path::Path;

use zed_extension_api::{self as zed, settings::LspSettings, LanguageServerId, Result};

const SERVER: &str = "hs-lsp";

struct Hydrosandbox;

impl zed::Extension for Hydrosandbox {
    fn new() -> Self {
        Hydrosandbox
    }

    // When the settings of the project give `lsp.hs-lsp.binary.path`, Zed starts that program
    // itself, with only `binary.arguments`, and does not call this function. This function is
    // for a project that names the server with no path: then the command is `hs` on the PATH of
    // the project with the argument `lsp`. The arms for a path stay for a Zed that calls this
    // function also with a path. The environment: the shell environment of the project.
    fn language_server_command(
        &mut self,
        _language_server_id: &LanguageServerId,
        worktree: &zed::Worktree,
    ) -> Result<zed::Command> {
        let binary = LspSettings::for_worktree(SERVER, worktree)
            .ok()
            .and_then(|settings| settings.binary);
        let (path, arguments) = match binary {
            Some(binary) => (binary.path, binary.arguments),
            None => (None, None),
        };
        let command = match path {
            Some(path) if Path::new(&path).is_absolute() => path,
            Some(path) => Path::new(&worktree.root_path())
                .join(path)
                .to_string_lossy()
                .into_owned(),
            None => worktree.which("hs").ok_or_else(|| {
                "hs is not on the PATH of this project: give lsp.hs-lsp.binary.path in \
                 .zed/settings.json"
                    .to_string()
            })?,
        };
        Ok(zed::Command {
            command,
            args: arguments.unwrap_or_else(|| vec!["lsp".to_string()]),
            env: worktree.shell_env(),
        })
    }
}

zed::register_extension!(Hydrosandbox);
