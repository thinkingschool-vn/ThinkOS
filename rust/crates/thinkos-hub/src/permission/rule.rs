//! Reading the entry of a connector in the catalog. An entry of a wrong shape is an error: Python would stop with an
//! exception there, and a guess could open something.

use serde_json::{Map, Value};

use super::{
    Class,
    pattern::matches,
    text::{scalar, strip},
};

type Fields = Map<String, Value>;

pub(crate) struct Malformed;

static NO_FIELDS: std::sync::LazyLock<Fields> = std::sync::LazyLock::new(Fields::new);

/// A connector, known to have the right shape.
#[derive(Clone, Copy)]
pub(crate) struct Connector<'a> {
    meta: &'a Fields,
    call_rules: &'a Fields,
    arg_rules: &'a Fields,
    sql_read_tools: &'a [Value],
}

/// What `call_rules` says about one tool that carries its real action in its arguments.
#[derive(Clone, Copy)]
pub(crate) struct CallRule<'a>(&'a Fields);

impl<'a> Connector<'a> {
    /// A connection the owner made by hand has an entry without rules, `{}`. `null` is no entry.
    pub(crate) fn read(rule: &'a Value) -> Result<Self, Malformed> {
        let Value::Object(rule) = rule else {
            return Err(Malformed);
        };
        let connector = Self {
            meta: fields(rule, "tool_meta")?,
            call_rules: fields(rule, "call_rules")?,
            arg_rules: fields(rule, "arg_rules")?,
            sql_read_tools: list(rule, "sql_read_tools")?,
        };
        for name in ["read", "write", "danger"] {
            list(connector.meta, name)?;
        }
        for name in ["read_values", "read_prefixes"] {
            list(connector.arg_rules, name)?;
        }
        if !matches!(
            connector.arg_rules.get("param"),
            None | Some(Value::Null | Value::String(_))
        ) {
            return Err(Malformed);
        }
        for rule in connector.call_rules.values() {
            CallRule::check(rule)?;
        }
        Ok(connector)
    }

    pub(crate) fn declares(&self, class: &str, tool: &str) -> bool {
        words(self.meta, class).any(|pattern| matches(tool, &pattern.to_lowercase()))
    }

    pub(crate) fn is_sql_read_tool(&self, tool: &str) -> bool {
        let mut names = self.sql_read_tools.iter().filter_map(scalar);
        names.any(|name| name.to_lowercase() == tool)
    }

    pub(crate) fn call_rule(&self, tool: &str) -> Option<CallRule<'a>> {
        let mut rules = self.call_rules.iter();
        let (_, rule) = rules.find(|(pattern, _)| matches(tool, &pattern.to_lowercase()))?;
        rule.as_object().map(CallRule)
    }

    /// The argument that names the action of a tool with several.
    pub(crate) fn action_argument(&self) -> Option<&'a str> {
        let name = self.arg_rules.get("param")?.as_str()?;
        (!name.is_empty()).then_some(name)
    }

    pub(crate) fn action_reads(&self, action: &Value) -> bool {
        // Python would compare the printed form of a list; that is no action anyone declared.
        let Some(action) = scalar(action) else {
            return false;
        };
        let action = action.to_lowercase();
        words(self.arg_rules, "read_values").any(|value| value.to_lowercase() == action)
            || words(self.arg_rules, "read_prefixes")
                .any(|prefix| action.starts_with(&prefix.to_lowercase()))
    }
}

impl<'a> CallRule<'a> {
    const LISTS: [&'static str; 6] = [
        "read_values",
        "write_values",
        "danger_values",
        "read_tokens",
        "write_tokens",
        "joined_words",
    ];

    fn check(rule: &Value) -> Result<(), Malformed> {
        let rule = rule.as_object().ok_or(Malformed)?;
        for name in Self::LISTS {
            list(rule, name)?;
        }
        for name in ["key", "items"] {
            if !matches!(rule.get(name), None | Some(Value::Null | Value::String(_))) {
                return Err(Malformed);
            }
        }
        match rule.get("else").map_or(Some(""), Value::as_str) {
            Some("" | "read" | "write" | "danger") => Ok(()),
            _ => Err(Malformed),
        }
    }

    /// The class of an action that the rule does not know.
    fn otherwise(&self) -> Class {
        match self.0.get("else").and_then(Value::as_str) {
            Some("read") => Class::Read,
            Some("write") => Class::Write,
            _ => Class::Danger,
        }
    }

    pub(crate) fn has_items(&self) -> bool {
        self.items_name().is_some()
    }

    fn items_name(&self) -> Option<&'a str> {
        self.0
            .get("items")
            .and_then(Value::as_str)
            .filter(|name| !name.is_empty())
    }

    /// The actions of one call; empty when the arguments do not hold any.
    fn actions<'b>(&self, args: &'b Value) -> &'b [Value] {
        match self.items_name() {
            Some(name) => args
                .get(name)
                .and_then(Value::as_array)
                .map_or(&[], Vec::as_slice),
            None => std::slice::from_ref(args),
        }
    }

    /// The lightest class the rule can give, for a list of tools where no arguments are known yet.
    pub(crate) fn floor(&self) -> Class {
        let has = |name| words(self.0, name).next().is_some();
        if has("read_values") || has("read_tokens") {
            return Class::Read;
        }
        if has("write_values") {
            return Class::Write;
        }
        self.otherwise()
    }

    /// The heaviest of all actions in the call.
    pub(crate) fn class_of(&self, args: &Value) -> Class {
        let actions = self.actions(args).iter();
        let heaviest = actions.map(|action| self.class_of_action(action)).max();
        heaviest.unwrap_or_else(|| self.otherwise())
    }

    fn class_of_action(&self, action: &Value) -> Class {
        let Some(name) = self.action_name(action).and_then(scalar) else {
            return self.otherwise();
        };
        let name = strip(&name);
        let listed =
            |list| words(self.0, list).any(|word| word.to_lowercase() == name.to_lowercase());
        if listed("read_values") {
            return Class::Read;
        }
        if listed("danger_values") {
            return Class::Danger;
        }
        if listed("write_values") {
            return Class::Write;
        }
        let verbs = self.join(split(&name.to_uppercase()));
        let knows = |list| words(self.0, list).any(|word| verbs.contains(&word.to_uppercase()));
        // An unknown name without any known verb is no read either.
        if knows("read_tokens") && !knows("write_tokens") {
            return Class::Read;
        }
        self.otherwise()
    }

    fn action_name<'b>(&self, action: &'b Value) -> Option<&'b Value>
    where
        'a: 'b,
    {
        let key = self
            .0
            .get("key")
            .and_then(Value::as_str)
            .unwrap_or_default();
        let given = action.as_object()?.get(key).filter(|name| !name.is_null());
        given.or_else(|| self.0.get("default").filter(|name| !name.is_null()))
    }

    /// An app name of several words, such as `SHARE_POINT`, becomes one: the verb in it is no verb.
    fn join(&self, verbs: Vec<String>) -> Vec<String> {
        let phrases: Vec<Vec<String>> = words(self.0, "joined_words")
            .map(|phrase| split(&phrase.to_uppercase()))
            .filter(|phrase| phrase.len() > 1)
            .collect();
        let mut joined = Vec::with_capacity(verbs.len());
        let mut rest = verbs.as_slice();
        while let Some((first, after)) = rest.split_first() {
            if let Some(phrase) = phrases.iter().find(|phrase| rest.starts_with(phrase)) {
                joined.push(phrase.concat());
                rest = &rest[phrase.len()..];
            } else {
                joined.push(first.clone());
                rest = after;
            }
        }
        joined
    }

    /// The names of the actions above `limit`, for the sentence that refuses them.
    pub(crate) fn names_above(&self, args: &Value, limit: Class) -> Vec<String> {
        let above = |action: &&Value| self.class_of_action(action) > limit;
        self.actions(args)
            .iter()
            .filter(above)
            .map(|action| self.shown_name(action))
            .collect()
    }

    fn shown_name(&self, action: &Value) -> String {
        let key = self
            .0
            .get("key")
            .and_then(Value::as_str)
            .unwrap_or_default();
        let truthy = |value: &&Value| super::text::is_truthy(value);
        let name = action
            .get(key)
            .filter(truthy)
            .or_else(|| self.0.get("default").filter(truthy));
        name.map_or_else(
            || "?".to_owned(),
            |name| scalar(name).unwrap_or_else(|| name.to_string()),
        )
    }
}

fn split(text: &str) -> Vec<String> {
    text.split(|c: char| !c.is_ascii_alphanumeric())
        .filter(|word| !word.is_empty())
        .map(str::to_owned)
        .collect()
}

fn fields<'a>(of: &'a Fields, name: &str) -> Result<&'a Fields, Malformed> {
    match of.get(name) {
        None | Some(Value::Null) => Ok(&NO_FIELDS),
        Some(Value::Object(fields)) => Ok(fields),
        Some(_) => Err(Malformed),
    }
}

fn list<'a>(of: &'a Fields, name: &str) -> Result<&'a [Value], Malformed> {
    match of.get(name) {
        None | Some(Value::Null) => Ok(&[]),
        Some(Value::Array(items)) if items.iter().all(|item| scalar(item).is_some()) => Ok(items),
        Some(_) => Err(Malformed),
    }
}

fn words(of: &Fields, name: &str) -> impl Iterator<Item = String> {
    let items = of.get(name).and_then(Value::as_array);
    items.into_iter().flatten().filter_map(scalar)
}
