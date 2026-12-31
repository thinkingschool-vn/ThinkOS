//! `_build_from` of `server/graph_builder.py`: nodes, edges, categories and stats.

use std::collections::{HashMap, HashSet};

use serde::Serialize;

use super::cache::Note;
use crate::BrainError;
use crate::pytext;

/// `FOLDER_COLORS`, in the order Python tries them.
const FOLDER_COLORS: [(&str, &str); 11] = [
    ("00", "#c77dff"),
    ("01", "#a96bff"),
    ("02", "#7c5cff"),
    ("03", "#d98cff"),
    ("04", "#8a9bff"),
    ("05", "#e07ad1"),
    ("06", "#b07aff"),
    ("07", "#9b8cff"),
    ("08", "#c9a3ff"),
    ("brain", "#c77dff"),
    ("wiki", "#7c5cff"),
];
const DEFAULT_COLOR: &str = "#9d7aff";
const TOP_CATEGORIES: usize = 8;

#[derive(Serialize)]
struct Node<'a> {
    id: String,
    label: &'a str,
    folder: &'a str,
    color: &'static str,
    path: String,
    links: u64,
    t: i64,
}

#[derive(Serialize)]
struct Edge<'a> {
    source: &'a str,
    target: &'a str,
}

#[derive(Serialize)]
struct Category {
    name: String,
    count: usize,
}

#[derive(Serialize)]
struct Stats {
    total_notes: usize,
    total_links: usize,
    orphans: usize,
    hidden: usize,
    all_notes: usize,
    all_links: usize,
    trimmed: usize,
    scan_capped: bool,
}

#[derive(Serialize)]
struct Body<'a> {
    nodes: Vec<&'a Node<'a>>,
    edges: Vec<Edge<'a>>,
    categories: Vec<Category>,
    stats: Stats,
}

pub(crate) struct Options {
    pub orphans: bool,
    pub max_nodes: usize,
    pub scan_capped: bool,
}

/// `Path(root).name`: empty for a drive or the top folder.
fn root_name(root: &str) -> &str {
    let separator = |c: char| c == '/' || (cfg!(windows) && c == '\\');
    let name = root
        .split(separator)
        .rfind(|part| !part.is_empty() && *part != ".")
        .unwrap_or("");
    let is_drive = cfg!(windows) && name.len() == 2 && name.ends_with(':');
    if is_drive { "" } else { name }
}

fn color(rel: &str) -> Result<&'static str, BrainError> {
    let top = pytext::lower(rel.split('/').next().unwrap_or(rel))?;
    let found = FOLDER_COLORS.iter().find(|(key, _)| top.starts_with(key));
    Ok(found.map_or(DEFAULT_COLOR, |&(_, color)| color))
}

struct Graph<'a> {
    nodes: Vec<Node<'a>>,
    /// The targets of the note behind each node.
    targets: Vec<&'a [String]>,
    index: HashMap<String, usize>,
}

/// One node per name; the note seen first wins.
fn nodes<'a>(roots: &'a [(&'a str, Vec<Note>)]) -> Result<Graph<'a>, BrainError> {
    let mut graph = Graph {
        nodes: Vec::new(),
        targets: Vec::new(),
        index: HashMap::new(),
    };
    for (root, notes) in roots {
        let root = root_name(root);
        for note in notes {
            let (folder, file) = match note.rel.split_once('/') {
                Some((top, _)) => (top, note.rel.rsplit('/').next().unwrap_or(&note.rel)),
                None => ("root", note.rel.as_str()),
            };
            let stem = file.strip_suffix(".md").unwrap_or(file);
            let id = pytext::lower(stem)?;
            if graph.index.contains_key(&id) {
                continue;
            }
            graph.index.insert(id.clone(), graph.nodes.len());
            graph.targets.push(&note.targets);
            graph.nodes.push(Node {
                id,
                label: stem,
                folder,
                color: color(&note.rel)?,
                path: format!("{root}/{}", note.rel),
                links: 0,
                t: note.stamp.born,
            });
        }
    }
    Ok(graph)
}

/// One edge per pair of existing notes, in the direction seen first. `links` counts both.
fn edges(graph: &mut Graph<'_>) -> Vec<(usize, usize)> {
    let mut seen = HashSet::new();
    let mut unique = Vec::new();
    for source in 0..graph.nodes.len() {
        for name in graph.targets[source] {
            let Some(&target) = graph.index.get(name) else {
                continue;
            };
            if target == source {
                continue;
            }
            graph.nodes[source].links += 1;
            graph.nodes[target].links += 1;
            if seen.insert((source.min(target), source.max(target))) {
                unique.push((source, target));
            }
        }
    }
    unique
}

/// Which nodes are drawn, and how many there were before the limit.
fn drawn(nodes: &[Node<'_>], options: &Options) -> (Vec<bool>, usize) {
    let linked = !options.orphans && nodes.iter().any(|n| n.links > 0);
    let mut keep: Vec<usize> = (0..nodes.len())
        .filter(|&i| !linked || nodes[i].links > 0)
        .collect();
    let wanted = keep.len();
    if options.max_nodes > 0 && wanted > options.max_nodes {
        // Most links first, then the newest, then by name.
        keep.sort_by(|&a, &b| {
            let (a, b) = (&nodes[a], &nodes[b]);
            (b.links, b.t, &a.id).cmp(&(a.links, a.t, &b.id))
        });
        keep.truncate(options.max_nodes);
    }
    let mut mask = vec![false; nodes.len()];
    for i in keep {
        mask[i] = true;
    }
    (mask, wanted)
}

/// `re.sub(r"^\d+\s*[-_.]\s*", "", cat).strip()`
pub(crate) fn category_name(folder: &str) -> &str {
    let digits = folder.trim_start_matches(pytext::is_decimal);
    let numbered = digits.len() < folder.len();
    let after = digits
        .trim_start_matches(pytext::is_space)
        .strip_prefix(['-', '_', '.']);
    pytext::strip(after.filter(|_| numbered).unwrap_or(folder))
}

/// How many drawn notes each parent folder has: the eight largest, ties in order of appearance.
fn categories(nodes: &[&Node<'_>]) -> Vec<Category> {
    let mut counts: Vec<Category> = Vec::new();
    let mut at: HashMap<&str, usize> = HashMap::new();
    for node in nodes {
        let parent = node.path.rsplit('/').nth(1).unwrap_or("root");
        let name = category_name(parent);
        if name.is_empty() {
            continue;
        }
        let i = *at.entry(name).or_insert_with(|| {
            counts.push(Category {
                name: name.to_owned(),
                count: 0,
            });
            counts.len() - 1
        });
        counts[i].count += 1;
    }
    counts.sort_by_key(|c| std::cmp::Reverse(c.count));
    counts.truncate(TOP_CATEGORIES);
    counts
}

/// The JSON body of `GET /graph`.
pub(crate) fn body(roots: &[(&str, Vec<Note>)], options: &Options) -> Result<Vec<u8>, BrainError> {
    let mut graph = nodes(roots)?;
    let all_edges = edges(&mut graph);
    let (mask, wanted) = drawn(&graph.nodes, options);
    let nodes: Vec<&Node<'_>> = graph
        .nodes
        .iter()
        .zip(&mask)
        .filter_map(|(node, &keep)| keep.then_some(node))
        .collect();
    let edges: Vec<Edge<'_>> = all_edges
        .iter()
        .filter(|&&(a, b)| mask[a] && mask[b])
        .map(|&(a, b)| Edge {
            source: &graph.nodes[a].id,
            target: &graph.nodes[b].id,
        })
        .collect();
    let stats = Stats {
        total_notes: nodes.len(),
        total_links: edges.len(),
        orphans: graph.nodes.iter().filter(|n| n.links == 0).count(),
        hidden: graph.nodes.len() - nodes.len(),
        all_notes: graph.nodes.len(),
        all_links: all_edges.len(),
        trimmed: wanted - nodes.len(),
        scan_capped: options.scan_capped,
    };
    let categories = categories(&nodes);
    Ok(serde_json::to_vec(&Body {
        nodes,
        edges,
        categories,
        stats,
    })?)
}

#[cfg(test)]
mod tests {
    use super::{category_name, root_name};

    #[test]
    fn number_prefixes_leave_the_category_name() {
        for (folder, want) in [
            ("07 - Wiki", "Wiki"),
            ("07Wiki", "07Wiki"),
            ("12_ a ", "a"),
            ("- x", "- x"),
            ("3.", ""),
        ] {
            assert_eq!(category_name(folder), want, "{folder}");
        }
    }

    #[test]
    fn the_root_name_is_the_last_part() {
        assert_eq!(root_name("/a/b/"), "b");
        assert_eq!(root_name("/a/b/."), "b");
        assert_eq!(root_name("/"), "");
    }
}
