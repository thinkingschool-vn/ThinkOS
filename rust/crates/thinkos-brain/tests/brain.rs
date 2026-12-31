//! The two routes on small brains. The wide comparison with Python is `parity/compare.py`.

// A test that cannot set itself up should stop loudly.
#![allow(clippy::unwrap_used)]

use std::fs;
use std::path::Path;

use serde_json::{Value, json};
use thinkos_brain::{BrainError, GraphCache, files_search};
use thinkos_types::plan::{Cancel, FilesSearch, Graph, SearchMode};

fn put(root: &Path, rel: &str, content: &[u8]) {
    let path = root.join(rel);
    fs::create_dir_all(path.parent().unwrap()).unwrap();
    fs::write(path, content).unwrap();
}

fn search(root: &Path, q: &str, mode: SearchMode) -> FilesSearch {
    FilesSearch {
        root: root.to_str().unwrap().to_owned(),
        ceiling: root.to_str().unwrap().to_owned(),
        q: q.to_owned(),
        limit: 50,
        mode,
        include_dirs: false,
        only_dirs: false,
    }
}

fn paths(body: &str) -> Vec<String> {
    let body: Value = serde_json::from_str(body).unwrap();
    let items = body["items"].as_array().unwrap();
    items
        .iter()
        .map(|item| item["path"].as_str().unwrap().to_owned())
        .collect()
}

#[test]
fn a_content_match_has_the_keys_and_offsets_of_python() {
    let dir = tempfile::tempdir().unwrap();
    put(dir.path(), "kho/a.md", "một\r\nhai Giá vé\r\n".as_bytes());
    let mut plan = search(&dir.path().join("kho"), "giá", SearchMode::All);
    plan.ceiling = dir.path().to_str().unwrap().to_owned();
    assert_eq!(
        files_search(&plan, &Cancel::default()).unwrap(),
        r#"{"items":[{"path":"kho/a.md","name":"a.md","ext":".md","snippet":"một hai Giá vé","line":2,"match":"content"}],"q":"giá","mode":"all"}"#
    );
}

#[test]
fn folders_come_before_files_and_skipped_folders_stay_out() {
    let dir = tempfile::tempdir().unwrap();
    for rel in [
        "note.txt",
        "b-note/x.bin",
        "a/note.md",
        ".git/note.md",
        "node_modules/note.md",
    ] {
        put(dir.path(), rel, b"");
    }
    let mut plan = search(dir.path(), "note", SearchMode::Name);
    plan.include_dirs = true;
    assert_eq!(
        paths(&files_search(&plan, &Cancel::default()).unwrap()),
        ["b-note", "note.txt", "a/note.md"]
    );
    plan.only_dirs = true;
    assert_eq!(
        paths(&files_search(&plan, &Cancel::default()).unwrap()),
        ["b-note"]
    );
}

#[test]
fn the_limit_keeps_the_first_matches_of_a_large_folder() {
    let dir = tempfile::tempdir().unwrap();
    for n in 0..600 {
        put(dir.path(), &format!("n{n:03}.md"), b"needle");
    }
    let mut plan = search(dir.path(), "needle", SearchMode::Content);
    plan.limit = 20;
    let found = paths(&files_search(&plan, &Cancel::default()).unwrap());
    let want: Vec<String> = (0..20).map(|n| format!("n{n:03}.md")).collect();
    assert_eq!(found, want);
}

fn graph_plan(root: &Path) -> Graph {
    Graph {
        roots: vec![root.to_str().unwrap().to_owned()],
        orphans: false,
        max_files: 50_000,
        max_nodes: 2_000,
    }
}

#[test]
fn the_graph_has_the_shape_of_the_python_answer() {
    let dir = tempfile::tempdir().unwrap();
    let root = dir.path().join("Brain");
    put(&root, "01 - Wiki/A.md", b"[[b]] [[B|again]] [[missing]]");
    put(&root, "b.md", b"[[a]]");
    put(&root, "alone.md", b"");
    let answer = GraphCache::new().graph(&graph_plan(&root)).unwrap();
    let mut body: Value = serde_json::from_slice(&answer.body).unwrap();
    for node in body["nodes"].as_array_mut().unwrap() {
        assert!(node["t"].as_i64().unwrap() > 0);
        node["t"] = json!(0);
    }
    assert_eq!(
        body,
        json!({
            "nodes": [
                {"id": "b", "label": "b", "folder": "root", "color": "#9d7aff",
                 "path": "Brain/b.md", "links": 2, "t": 0},
                {"id": "a", "label": "A", "folder": "01 - Wiki", "color": "#a96bff",
                 "path": "Brain/01 - Wiki/A.md", "links": 2, "t": 0}
            ],
            "edges": [{"source": "b", "target": "a"}],
            "categories": [{"name": "Brain", "count": 1}, {"name": "Wiki", "count": 1}],
            "stats": {"total_notes": 2, "total_links": 1, "orphans": 1, "hidden": 1,
                      "all_notes": 3, "all_links": 1, "trimmed": 0, "scan_capped": false}
        })
    );
}

#[test]
fn the_tag_changes_with_the_notes_and_only_then() {
    let dir = tempfile::tempdir().unwrap();
    put(dir.path(), "a.md", b"[[b]]");
    put(dir.path(), "b.md", b"");
    let (cache, plan) = (GraphCache::new(), graph_plan(dir.path()));
    let first = cache.graph(&plan).unwrap();
    assert!(first.etag.starts_with("\"g-") && first.etag.len() == 28);
    assert_eq!(cache.clone().graph(&plan).unwrap().etag, first.etag);
    assert_eq!(GraphCache::new().graph(&plan).unwrap().etag, first.etag);
    put(dir.path(), "b.md", b"[[a]] edited");
    let edited = cache.graph(&plan).unwrap();
    assert_ne!(edited.etag, first.etag);
    assert_ne!(edited.body, first.body);
}

#[test]
fn requests_at_the_same_time_get_the_same_answer() {
    let dir = tempfile::tempdir().unwrap();
    for n in 0..300 {
        put(
            dir.path(),
            &format!("n{n}.md"),
            format!("[[n{}]]", n + 1).as_bytes(),
        );
    }
    let (cache, plan) = (GraphCache::new(), graph_plan(dir.path()));
    let answers: Vec<_> = std::thread::scope(|scope| {
        let running: Vec<_> = (0..6)
            .map(|_| scope.spawn(|| cache.graph(&plan).unwrap()))
            .collect();
        running.into_iter().map(|r| r.join().unwrap()).collect()
    });
    // One body, not six equal ones: the later requests took the kept answer.
    assert!(
        answers
            .iter()
            .all(|a| a.body.as_ptr() == answers[0].body.as_ptr())
    );
}

#[cfg(unix)]
#[test]
fn search_does_not_follow_directory_links() {
    let dir = tempfile::tempdir().unwrap();
    put(dir.path(), "outside/needle.md", b"");
    put(dir.path(), "kho/a.md", b"");
    std::os::unix::fs::symlink(dir.path().join("outside"), dir.path().join("kho/link")).unwrap();
    let plan = search(&dir.path().join("kho"), "needle", SearchMode::Name);
    assert!(paths(&files_search(&plan, &Cancel::default()).unwrap()).is_empty());
}

#[test]
fn a_ceiling_that_does_not_hold_the_root_is_left_to_python() {
    let dir = tempfile::tempdir().unwrap();
    let mut plan = search(dir.path(), "a", SearchMode::Name);
    plan.ceiling = dir.path().join("elsewhere").to_str().unwrap().to_owned();
    assert!(matches!(
        files_search(&plan, &Cancel::default()),
        Err(BrainError::Unsupported(_))
    ));
}

#[test]
fn a_file_of_a_million_bytes_is_searched_and_a_larger_one_is_not() {
    let dir = tempfile::tempdir().unwrap();
    let mut content = vec![b'x'; 1_000_000];
    content[..6].copy_from_slice(b"needle");
    put(dir.path(), "fits.md", &content);
    content.push(b'x');
    put(dir.path(), "large.md", &content);
    let plan = search(dir.path(), "needle", SearchMode::Content);
    assert_eq!(
        paths(&files_search(&plan, &Cancel::default()).unwrap()),
        ["fits.md"]
    );
}

#[test]
fn a_search_nobody_waits_for_stops() {
    let dir = tempfile::tempdir().unwrap();
    put(dir.path(), "a.md", b"");
    let gone = Cancel::default();
    gone.cancel();
    let plan = search(dir.path(), "a", SearchMode::Name);
    assert!(matches!(
        files_search(&plan, &gone),
        Err(BrainError::Cancelled)
    ));
}

#[test]
fn a_note_of_another_size_is_read_again_even_with_the_same_time() {
    let dir = tempfile::tempdir().unwrap();
    put(dir.path(), "a.md", b"[[b]]");
    put(dir.path(), "b.md", b"");
    let modified = fs::metadata(dir.path().join("a.md"))
        .unwrap()
        .modified()
        .unwrap();
    let (cache, plan) = (GraphCache::new(), graph_plan(dir.path()));
    let linked = cache.graph(&plan).unwrap();
    put(dir.path(), "a.md", b"no link any more");
    let file = fs::File::options()
        .write(true)
        .open(dir.path().join("a.md"))
        .unwrap();
    file.set_modified(modified).unwrap();
    drop(file);
    let edited: Value = serde_json::from_slice(&cache.graph(&plan).unwrap().body).unwrap();
    assert_ne!(linked.body, edited.to_string().as_bytes());
    assert_eq!(edited["stats"]["total_links"], 0);
}

#[cfg(windows)]
#[test]
fn search_goes_into_a_junction_as_python_does() {
    let dir = tempfile::tempdir().unwrap();
    put(dir.path(), "outside/needle.md", b"");
    put(dir.path(), "kho/a.md", b"");
    junction::create(dir.path().join("outside"), dir.path().join("kho/link")).unwrap();
    let plan = search(&dir.path().join("kho"), "needle", SearchMode::Name);
    assert_eq!(
        paths(&files_search(&plan, &Cancel::default()).unwrap()),
        ["link/needle.md"]
    );
}

#[cfg(windows)]
#[test]
fn a_note_that_could_not_be_read_is_tried_again() {
    use std::os::windows::fs::OpenOptionsExt;
    let dir = tempfile::tempdir().unwrap();
    put(dir.path(), "a.md", b"[[b]]");
    put(dir.path(), "b.md", b"");
    let links = |cache: &GraphCache| {
        let body = cache.graph(&graph_plan(dir.path())).unwrap().body;
        serde_json::from_slice::<Value>(&body).unwrap()["stats"]["total_links"].clone()
    };
    let cache = GraphCache::new();
    let held = fs::File::options()
        .read(true)
        .share_mode(0)
        .open(dir.path().join("a.md"))
        .unwrap();
    assert_eq!(links(&cache), 0);
    drop(held);
    assert_eq!(links(&cache), 1);
}

#[cfg(windows)]
#[test]
fn a_junction_to_nowhere_is_left_to_python() {
    let dir = tempfile::tempdir().unwrap();
    let kho = dir.path().join("kho");
    put(dir.path(), "outside/x", b"");
    put(&kho, "a.md", b"");
    junction::create(dir.path().join("outside"), kho.join("needle")).unwrap();
    fs::remove_dir_all(dir.path().join("outside")).unwrap();
    assert!(matches!(
        files_search(
            &search(&kho, "needle", SearchMode::Name),
            &Cancel::default()
        ),
        Err(BrainError::Unsupported(_))
    ));
}

#[test]
fn an_odd_question_is_not_blamed_on_the_folder() {
    let dir = tempfile::tempdir().unwrap();
    let plan = search(dir.path(), "\u{1c89}", SearchMode::Name);
    assert!(matches!(
        files_search(&plan, &Cancel::default()),
        Err(BrainError::Question(_))
    ));
}
