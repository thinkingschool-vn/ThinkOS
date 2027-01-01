//! Windows gives a child every handle that is marked as inheritable, and whoever starts this server marks its output:
//! often the log file. No program that we start should hold it.

use std::io;

use filedescriptor::{FileDescriptor, StdioDescriptor};

/// Puts copies that are not inherited in the place of the standard handles. Call it before any other thread runs.
pub fn keep_own_handles() {
    // One that does not exist, as in a service, cannot be inherited either.
    let old = [
        FileDescriptor::redirect_stdio(&io::stdin(), StdioDescriptor::Stdin).ok(),
        FileDescriptor::redirect_stdio(&io::stdout(), StdioDescriptor::Stdout).ok(),
        FileDescriptor::redirect_stdio(&io::stderr(), StdioDescriptor::Stderr).ok(),
    ];
    // Together at the end: output and errors can be one and the same handle.
    drop(old);
}
