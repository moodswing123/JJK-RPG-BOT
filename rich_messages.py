"""Bot-wide Telegram Rich Message card rendering with a legacy PTB fallback.

Rich Message callback buttons use Telegram's normal CallbackQuery updates, so
existing callback routing remains the source of truth. If Telegram rejects the
new API method or a keyboard contains an unsupported button type, PTB's standard
send/edit method is used with its ordinary inline keyboard.
"""

from __future__ import annotations

import html
import inspect
import logging
import mimetypes
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from telegram import Bot, InlineKeyboardButton, InlineKeyboardMarkup, InputFile, Message

from telegram_api import _try_bot_api, _try_bot_api_multipart

logger = logging.getLogger(__name__)

_ALLOWED_TAGS = {
    "p", "br", "b", "strong", "i", "em", "u", "ins", "s", "strike",
    "del", "code", "pre", "blockquote", "h1", "h2", "h3", "h4", "h5",
    "h6", "ul", "ol", "li", "table", "tr", "th", "td", "caption",
    "hr", "tg-spoiler", "details", "summary", "sub", "sup", "a",
    "figure", "figcaption", "img",
}
_VOID_TAGS = {"br", "hr", "img"}
_SKIP_TAGS = {"script", "style", "iframe", "object", "svg", "math"}


class _TelegramRichSanitizer(HTMLParser):
    """Keep only Rich-HTML-compatible tags and safe link attributes."""

    allowed_tags = _ALLOWED_TAGS

    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.parts: list[str] = []
        self.skip_depth = 0
        self.open_tags: list[str] = []

    def handle_starttag(self, tag: str, attrs):
        tag = tag.lower()
        if self.skip_depth:
            if tag in _SKIP_TAGS:
                self.skip_depth += 1
            return
        if tag in _SKIP_TAGS:
            self.skip_depth = 1
            return
        if tag not in _ALLOWED_TAGS:
            return
        safe_attrs = ""
        if tag == "a":
            href = next((value for name, value in attrs if name.lower() == "href"), None)
            if href and _safe_link(href):
                safe_attrs = f' href="{html.escape(href, quote=True)}"'
        if tag == "img":
            src = next((value for name, value in attrs if name.lower() == "src"), None)
            if src and (
                _safe_link(src)
                and (src.strip().lower().startswith(("http://", "https://"))
                     or re.fullmatch(r"tg://photo\?id=[A-Za-z0-9_-]+", src.strip()))
            ):
                safe_attrs = f' src="{html.escape(src, quote=True)}"'
        if tag == "td" or tag == "th":
            colspan = next((v for k, v in attrs if k.lower() == "colspan"), None)
            rowspan = next((v for k, v in attrs if k.lower() == "rowspan"), None)
            for name, value in (("colspan", colspan), ("rowspan", rowspan)):
                if value and str(value).isdigit() and int(value) <= 64:
                    safe_attrs += f' {name}="{int(value)}"'
        if tag in _VOID_TAGS:
            self.parts.append(f"<{tag}{safe_attrs}/>")
        else:
            self.parts.append(f"<{tag}{safe_attrs}>")
            self.open_tags.append(tag)

    def handle_endtag(self, tag: str):
        tag = tag.lower()
        if self.skip_depth:
            if tag in _SKIP_TAGS:
                self.skip_depth = max(0, self.skip_depth - 1)
            return
        if tag not in self.allowed_tags or tag in _VOID_TAGS or tag not in self.open_tags:
            return
        # Close nested tags in a valid order when malformed or untrusted HTML
        # contains mismatched closing tags.
        while self.open_tags:
            opened = self.open_tags.pop()
            self.parts.append(f"</{opened}>")
            if opened == tag:
                break

    def handle_data(self, data: str):
        if not self.skip_depth:
            self.parts.append(html.escape(data, quote=False))

    def handle_entityref(self, name: str):
        if not self.skip_depth:
            self.parts.append(f"&{name};")

    def handle_charref(self, name: str):
        if not self.skip_depth:
            self.parts.append(f"&#{name};")

    def handle_comment(self, data: str):
        return

    def finish(self) -> str:
        while self.open_tags:
            self.parts.append(f"</{self.open_tags.pop()}>")
        return "".join(self.parts)


def _safe_link(value: str) -> bool:
    lowered = value.strip().lower()
    return lowered.startswith(("https://", "http://", "tg://", "mailto:", "tel:"))


def _markdown_html(text: str, parse_mode: Any = None) -> str:
    """Translate Telegram Markdown to the subset accepted by Rich Messages."""
    source = str(text or "")
    mode = getattr(parse_mode, "value", parse_mode)
    if mode and "markdown" not in str(mode).lower():
        # HTML and entity modes are not reinterpreted as Markdown. HTML still
        # passes through the sanitizer below; entity formatting is retained in
        # the plain text body if it cannot be represented safely here.
        if "html" in str(mode).lower():
            return _sanitize(source)
        source = re.sub(r"[*_`~]", "", source)
    source, pipe_tables = _extract_markdown_pipe_tables(source)
    if not mode:
        generated = _plain_html_with_metric_tables(source)
        for token, table_html in pipe_tables.items():
            generated = generated.replace(f"<p>{token}</p>", table_html)
        return _sanitize(generated)
    source = _pipe_metrics_to_tables(source)
    try:
        import markdown

        generated = markdown.markdown(
            source,
            extensions=["tables", "nl2br", "sane_lists"],
            output_format="html",
        )
    except ImportError:
        fallback_parts = []
        for line in source.splitlines():
            token = line.strip()
            if token in pipe_tables:
                fallback_parts.append(pipe_tables[token])
            elif line.strip():
                fallback_parts.append("<p>" + html.escape(line, quote=False) + "</p>")
            else:
                fallback_parts.append("<br/>")
        generated = "".join(fallback_parts)
    for token, table_html in pipe_tables.items():
        generated = re.sub(rf"<p>\s*{re.escape(token)}\s*</p>", table_html, generated)
    return _sanitize(generated)


def _split_markdown_pipe_row(line: str) -> list[str]:
    """Split a Markdown table row while tolerating optional outer pipes."""
    source = str(line).strip()
    if source.startswith("|"):
        source = source[1:]
    if source.endswith("|"):
        source = source[:-1]
    return [cell.strip() for cell in source.split("|")]


def _extract_markdown_pipe_tables(source: str) -> tuple[str, dict[str, str]]:
    """Replace valid pipe-table blocks with safe placeholders and HTML tables."""
    lines = str(source or "").splitlines()
    output = []
    tables = {}
    index = 0
    line_no = 0
    fence_char = None
    while line_no < len(lines):
        line = lines[line_no]
        fence = re.match(r"^\s*(```+|~~~+)", line)
        if fence:
            marker = fence.group(1)[0]
            fence_char = None if fence_char == marker else (marker if fence_char is None else fence_char)
            output.append(line)
            line_no += 1
            continue
        if fence_char is not None or line_no + 1 >= len(lines):
            output.append(line)
            line_no += 1
            continue

        header = _split_markdown_pipe_row(line)
        separator = _split_markdown_pipe_row(lines[line_no + 1])
        valid_separator = (
            len(header) >= 2 and len(separator) == len(header)
            and all(re.fullmatch(r":?-{3,}:?", cell.replace(" ", "")) for cell in separator)
        )
        if not valid_separator:
            output.append(line)
            line_no += 1
            continue

        table_rows = [header]
        line_no += 2
        while line_no < len(lines) and lines[line_no].strip():
            row = _split_markdown_pipe_row(lines[line_no])
            if len(row) != len(header):
                break
            table_rows.append(row)
            line_no += 1

        token = f"MANUSRICHPIPE_TABLE_{index}_TOKEN"
        index += 1
        header_html = "".join(f"<th>{html.escape(cell, quote=False)}</th>" for cell in table_rows[0])
        body_html = "".join(
            "<tr>" + "".join(f"<td>{html.escape(cell, quote=False)}</td>" for cell in row) + "</tr>"
            for row in table_rows[1:]
        )
        tables[token] = f"<table><tr>{header_html}</tr>{body_html}</table>"
        output.extend(("", token, ""))
    return "\n".join(output), tables


def _pipe_metrics_to_tables(source: str) -> str:
    """Turn common compact ``HP: … | CE: …`` rows into mobile-safe tables."""
    lines = []
    for line in source.splitlines():
        cells = [part.strip() for part in line.split("|")]
        if 2 <= len(cells) <= 5 and all(":" in cell for cell in cells):
            labels, values = [], []
            for cell in cells:
                label, value = cell.split(":", 1)
                labels.append(label.strip())
                values.append(value.strip())
            lines.extend([
                "| " + " | ".join(labels) + " |",
                "| " + " | ".join("---" for _ in labels) + " |",
                "| " + " | ".join(values) + " |",
            ])
        else:
            lines.append(line)
    return "\n".join(lines)


def _plain_html_with_metric_tables(source: str) -> str:
    """Keep plain text literal while promoting compact metric rows to tables."""
    parts = []
    for line in str(source or "").splitlines():
        cells = [part.strip() for part in line.split("|")]
        if 2 <= len(cells) <= 5 and all(":" in cell for cell in cells):
            labels, values = [], []
            for cell in cells:
                label, value = cell.split(":", 1)
                labels.append(html.escape(label.strip(), quote=False))
                values.append(html.escape(value.strip(), quote=False))
            parts.append(
                "<table><tr>" + "".join(f"<th>{value}</th>" for value in labels) +
                "</tr><tr>" + "".join(f"<td>{value}</td>" for value in values) + "</tr></table>"
            )
        elif line.strip():
            parts.append("<p>" + html.escape(line, quote=False) + "</p>")
        else:
            parts.append("<br/>")
    return "".join(parts)


def _sanitize(source: str) -> str:
    parser = _TelegramRichSanitizer()
    parser.feed(source)
    parser.close()
    return parser.finish()


def _plain_title(text: str) -> tuple[str, str]:
    lines = str(text or "").strip().splitlines()
    if not lines:
        return "Jujutsu High", ""
    title = re.sub(r"[*_`#]", "", lines[0]).strip()
    if len(title) > 120:
        return "Jujutsu High", str(text)
    return title or "Jujutsu High", "\n".join(lines[1:]).strip()


def _markup_dict(reply_markup) -> dict | None:
    if reply_markup is None:
        return None
    if hasattr(reply_markup, "to_dict"):
        return reply_markup.to_dict()
    return reply_markup if isinstance(reply_markup, dict) else None


def inline_keyboard_to_rich_html(reply_markup) -> str | None:
    """Return Rich-HTML button rows, or None if the keyboard can't be mapped."""
    markup = _markup_dict(reply_markup)
    if not markup:
        return "" if reply_markup is None else None
    rows = markup.get("inline_keyboard")
    if not isinstance(rows, list):
        return None
    result = []
    for row in rows:
        buttons = []
        for button in row:
            if not isinstance(button, dict) or not isinstance(button.get("text"), str):
                return None
            label = html.escape(button["text"], quote=False)
            style = button.get("style")
            if style not in {"danger", "success", "primary", "link"}:
                lowered = button["text"].lower()
                if any(word in lowered for word in ("clear", "disable", "decline", "flee", "cancel")):
                    style = "danger"
                elif any(word in lowered for word in ("accept", "confirm", "verify", "begin", "enable")):
                    style = "success"
                else:
                    style = "primary"
            if "callback_data" in button:
                data = str(button["callback_data"])
                if not 1 <= len(data.encode("utf-8")) <= 64:
                    return None
                buttons.append(
                    f'<tg-button type="callback_data" style="{style}" '
                    f'data="{html.escape(data, quote=True)}">{label}</tg-button>'
                )
            elif "url" in button:
                url = str(button["url"])
                if not _safe_link(url):
                    return None
                buttons.append(
                    f'<tg-button type="url" style="{style}" '
                    f'url="{html.escape(url, quote=True)}">{label}</tg-button>'
                )
            elif "web_app" in button and isinstance(button["web_app"], dict):
                url = str(button["web_app"].get("url", ""))
                if not url.startswith("https://"):
                    return None
                buttons.append(
                    f'<tg-button type="web_app" url="{html.escape(url, quote=True)}">{label}</tg-button>'
                )
            elif "copy_text" in button and isinstance(button["copy_text"], dict):
                copied = str(button["copy_text"].get("text", ""))
                buttons.append(
                    f'<tg-button type="copy_text" text="{html.escape(copied, quote=True)}">{label}</tg-button>'
                )
            else:
                # Do not silently omit an action. Send the old keyboard through
                # the PTB fallback if this button type is not supported here.
                return None
        if buttons:
            result.append("<tg-button-row>" + "".join(buttons) + "</tg-button-row>")
    return "".join(result)


_PRIVATE_NAVIGATION = (
    ("🏠 Home", "nav:home"),
    ("🎭 Characters", "nav:characters"),
    ("🏪 Shop", "nav:shop"),
    ("👤 Profile", "nav:profile"),
)
_BATTLE_ACTIONS = (
    ("⚔️ Attack", "battle:attack"),
    ("📋 Moves", "battle:moves"),
    ("💨 Flee", "battle:flee"),
)


def _screen_actions(text: str, private_chat: bool, reply_markup=None):
    """Keep personal navigation and battle state out of shared group messages."""
    if not private_chat:
        return []
    title, _ = _plain_title(text)
    lowered = title.lower()
    if any(word in lowered for word in ("admin", "force join", "slot management")):
        return []
    markup = _markup_dict(reply_markup)
    if markup:
        for row in markup.get("inline_keyboard", []):
            for button in row:
                data = str(button.get("callback_data", "")) if isinstance(button, dict) else ""
                if data.startswith(("admin:", "fj:")):
                    return []
    if "challenge" not in lowered and any(
        word in lowered for word in ("battle", "round", "cursed spirit", "moves")
    ):
        return [_BATTLE_ACTIONS]
    return [_PRIVATE_NAVIGATION]


def _screen_actions_html(text: str, private_chat: bool, reply_markup=None) -> str:
    rows = []
    for action_row in _screen_actions(text, private_chat, reply_markup):
        buttons = "".join(
            f'<tg-button type="callback_data" style="primary" data="{data}">{html.escape(label)}</tg-button>'
            for label, data in action_row
        )
        rows.append(f"<tg-button-row>{buttons}</tg-button-row>")
    return "".join(rows)


def _fallback_keyboard(reply_markup, text: str, private_chat: bool):
    """Mirror contextual Rich Message actions in PTB fallback keyboards."""
    actions = _screen_actions(text, private_chat, reply_markup)
    if not actions:
        return reply_markup
    markup = _markup_dict(reply_markup)
    if reply_markup is not None and (not markup or not isinstance(markup.get("inline_keyboard"), list)):
        return reply_markup
    rows = list(markup.get("inline_keyboard", [])) if markup else []
    for action_row in actions:
        rows.append([InlineKeyboardButton(label, callback_data=data) for label, data in action_row])
    return InlineKeyboardMarkup(rows)


def _is_private_chat(chat_id) -> bool:
    try:
        return int(chat_id) > 0
    except (TypeError, ValueError):
        return False


def _fallback_call(method, leading_args, extra_args, kwargs, markup):
    """Replace reply_markup safely whether callers supplied it positionally or by name."""
    forwarded_args = list(extra_args)
    forwarded_kwargs = dict(kwargs)
    parameters = list(inspect.signature(method).parameters)
    try:
        markup_index = parameters.index("reply_markup") - len(leading_args) - 1
    except ValueError:
        markup_index = -1
    if markup_index >= 0 and len(forwarded_args) > markup_index:
        forwarded_args[markup_index] = markup
    else:
        forwarded_kwargs["reply_markup"] = markup
    return forwarded_args, forwarded_kwargs


def render_rich_card(
    text: str,
    parse_mode: Any = None,
    reply_markup=None,
    *,
    private_chat: bool = False,
) -> str | None:
    """Create a branded Rich Message card, or None if controls can't be embedded."""
    buttons = inline_keyboard_to_rich_html(reply_markup)
    if buttons is None:
        return None
    title, body = _plain_title(text)
    body_html = _markdown_html(body, parse_mode) if body else ""
    title_html = html.escape(title, quote=False)
    return (
        "<blockquote><b>JUJUTSU HIGH</b> · <i>RPG INTERFACE</i></blockquote>"
        f"<h3>{title_html}</h3>"
        f"{body_html}"
        f"{buttons}"
        f"{_screen_actions_html(text, private_chat, reply_markup)}"
        "<blockquote><i>JJK RPG · Your story continues</i></blockquote>"
    )


def _value(value):
    if hasattr(value, "value"):
        return value.value
    getter = getattr(value, "get_value", None)
    if callable(getter):
        try:
            return getter()
        except TypeError:
            return value
    return value


def _to_dict(value):
    if value is None:
        return None
    if hasattr(value, "to_dict"):
        return value.to_dict()
    return value


def _set_if_present(payload: dict, key: str, value):
    value = _value(value)
    if value is not None:
        payload[key] = _to_dict(value)


def _photo_source_and_options(photo):
    """Return an InputMediaPhoto source plus supported visual options."""
    options = {}
    if getattr(photo, "type", None) == "photo" and hasattr(photo, "media"):
        for key in ("has_spoiler", "show_caption_above_media"):
            value = _value(getattr(photo, key, None))
            if value is not None:
                options[key] = bool(value)
        return photo.media, options
    if hasattr(photo, "file_id"):
        return photo.file_id, options
    return photo, options


def _rich_photo_media(photo, media_id="main_photo"):
    """Build InputRichMessageMedia and an optional multipart attachment."""
    source, options = _photo_source_and_options(photo)
    files = {}
    file_tuple = None
    if isinstance(source, InputFile):
        file_tuple = (
            source.filename or "image.png",
            source.input_file_content,
            source.mimetype or "image/png",
        )
    elif isinstance(source, Path):
        filename = source.name
        file_tuple = (filename, source.read_bytes(), mimetypes.guess_type(filename)[0] or "image/png")
    elif isinstance(source, bytes):
        file_tuple = ("image.png", source, "image/png")
    elif hasattr(source, "read"):
        filename = getattr(source, "name", None) or "image.png"
        if isinstance(filename, bytes):
            filename = filename.decode("utf-8", errors="ignore")
        filename = Path(str(filename)).name
        old_position = None
        try:
            old_position = source.tell()
            source.seek(0)
        except Exception:
            pass
        content = source.read()
        if old_position is not None:
            try:
                source.seek(old_position)
            except Exception:
                pass
        if isinstance(content, str):
            content = content.encode()
        file_tuple = (filename, content, mimetypes.guess_type(filename)[0] or "image/png")

    if file_tuple is not None:
        filename, content, content_type = file_tuple
        files[media_id] = (filename, content, content_type)
        media_source = f"attach://{media_id}"
    elif isinstance(source, str) and source.strip():
        media_source = source.strip()
    else:
        return None, {}, None

    input_media = {"type": "photo", "media": media_source, **options}
    block = {"id": media_id, "media": input_media}
    image_ref = f"tg://photo?id={media_id}"
    return block, files, image_ref


def _rich_photo_html(caption, parse_mode, reply_markup, private_chat, image_ref):
    card = render_rich_card(
        caption or "Jujutsu High", parse_mode, reply_markup, private_chat=private_chat
    )
    if card is None:
        return None
    image = f'<figure><img src="{html.escape(image_ref, quote=True)}"/></figure>'
    return image + card


class RichMessageBot(Bot):
    """PTB Bot that sends and edits Telegram Rich Messages when available."""

    async def send_legacy_message(self, *args, **kwargs):
        """Bypass the Rich Message attempt and use PTB's stable Bot API call."""
        return await super().send_message(*args, **kwargs)

    async def send_photo(self, chat_id, photo, *args, **kwargs):
        bound = None
        try:
            bound = inspect.signature(Bot.send_photo).bind(self, chat_id, photo, *args, **kwargs)
            bound.apply_defaults()
            params = bound.arguments
            markup = params.get("reply_markup")
            media_block, files, image_ref = _rich_photo_media(photo)
            rich_html = _rich_photo_html(
                params.get("caption"), params.get("parse_mode"), markup,
                _is_private_chat(params.get("chat_id")), image_ref,
            ) if media_block else None
            if rich_html is not None:
                payload = {
                    "chat_id": params.get("chat_id"),
                    "rich_message": {"html": rich_html, "media": [media_block]},
                }
                for key in (
                    "message_thread_id", "business_connection_id", "message_effect_id",
                    "disable_notification", "protect_content", "allow_paid_broadcast",
                ):
                    _set_if_present(payload, key, params.get(key))
                reply_parameters = _to_dict(params.get("reply_parameters"))
                reply_to = _value(params.get("reply_to_message_id"))
                if reply_parameters:
                    payload["reply_parameters"] = reply_parameters
                elif reply_to is not None:
                    payload["reply_parameters"] = {"message_id": reply_to}
                    without = _value(params.get("allow_sending_without_reply"))
                    if without is not None:
                        payload["reply_parameters"]["allow_sending_without_reply"] = bool(without)
                for key in ("has_spoiler", "show_caption_above_media"):
                    value = _value(params.get(key))
                    if value is not None:
                        media_block["media"][key] = bool(value)
                payload.update(params.get("api_kwargs") or {})
                if files:
                    result = await _try_bot_api_multipart(self.token, "sendRichMessage", payload, files)
                else:
                    result = await _try_bot_api(self.token, "sendRichMessage", payload)
                if result is not None:
                    return Message.de_json(result, self)
        except Exception as exc:
            logger.warning("Rich photo send preparation failed (%s); using PTB", type(exc).__name__)

        params = bound.arguments if bound else {}
        caption = str(_value(params.get("caption", kwargs.get("caption"))) or "")
        if len(caption) > 1024:
            caption = re.sub(r"[*_`~\[\]()\\]", "", caption)[:1022].rstrip() + "…"
        markup = _fallback_keyboard(
            params.get("reply_markup", kwargs.get("reply_markup")), caption,
            _is_private_chat(params.get("chat_id", chat_id)),
        )
        forwarded_args, forwarded_kwargs = _fallback_call(
            Bot.send_photo, (chat_id, photo), args, kwargs, markup
        )
        if args:
            forwarded_args[0] = caption
        else:
            forwarded_kwargs["caption"] = caption or None
        return await super().send_photo(chat_id, photo, *forwarded_args, **forwarded_kwargs)

    async def edit_message_media(self, media, *args, **kwargs):
        bound = None
        try:
            bound = inspect.signature(Bot.edit_message_media).bind(self, media, *args, **kwargs)
            bound.apply_defaults()
            params = bound.arguments
            markup = params.get("reply_markup")
            media_block, files, image_ref = _rich_photo_media(media)
            caption = getattr(media, "caption", None)
            parse_mode = getattr(media, "parse_mode", None)
            rich_html = _rich_photo_html(
                caption, parse_mode, markup, _is_private_chat(params.get("chat_id")), image_ref,
            ) if media_block and getattr(media, "type", None) == "photo" else None
            # Telegram does not allow uploading a new file when editing inline messages.
            if rich_html is not None and not (files and params.get("inline_message_id")):
                payload = {
                    "rich_message": {"html": rich_html, "media": [media_block]},
                    "chat_id": params.get("chat_id"),
                    "message_id": params.get("message_id"),
                    "inline_message_id": params.get("inline_message_id"),
                }
                _set_if_present(payload, "business_connection_id", params.get("business_connection_id"))
                payload = {key: value for key, value in payload.items() if value is not None}
                payload.update(params.get("api_kwargs") or {})
                if files:
                    result = await _try_bot_api_multipart(self.token, "editMessageText", payload, files)
                else:
                    result = await _try_bot_api(self.token, "editMessageText", payload)
                if result is not None:
                    return Message.de_json(result, self) if isinstance(result, dict) else result
        except Exception as exc:
            logger.warning("Rich photo edit preparation failed (%s); using PTB", type(exc).__name__)

        params = bound.arguments if bound else {}
        caption = str(getattr(media, "caption", None) or "")
        markup = _fallback_keyboard(
            params.get("reply_markup", kwargs.get("reply_markup")), caption,
            _is_private_chat(params.get("chat_id", kwargs.get("chat_id"))),
        )
        forwarded_args, forwarded_kwargs = _fallback_call(
            Bot.edit_message_media, (media,), args, kwargs, markup
        )
        return await super().edit_message_media(media, *forwarded_args, **forwarded_kwargs)

    async def send_message(self, chat_id, text, *args, **kwargs):
        bound = None
        try:
            bound = inspect.signature(Bot.send_message).bind(self, chat_id, text, *args, **kwargs)
            bound.apply_defaults()
            params = bound.arguments
            markup = params.get("reply_markup")
            private_chat = _is_private_chat(params.get("chat_id"))
            rich_html = render_rich_card(
                text, params.get("parse_mode"), markup, private_chat=private_chat
            )
            if rich_html is not None:
                payload = {"chat_id": chat_id, "rich_message": {"html": rich_html}}
                for key in (
                    "message_thread_id", "business_connection_id", "message_effect_id",
                    "disable_notification", "protect_content", "allow_paid_broadcast",
                ):
                    _set_if_present(payload, key, params.get(key))
                reply_parameters = _to_dict(params.get("reply_parameters"))
                reply_to = _value(params.get("reply_to_message_id"))
                if reply_parameters:
                    payload["reply_parameters"] = reply_parameters
                elif reply_to is not None:
                    payload["reply_parameters"] = {"message_id": reply_to}
                    without = _value(params.get("allow_sending_without_reply"))
                    if without is not None:
                        payload["reply_parameters"]["allow_sending_without_reply"] = bool(without)
                api_kwargs = params.get("api_kwargs") or {}
                payload.update(api_kwargs)
                result = await _try_bot_api(self.token, "sendRichMessage", payload)
                if result is not None:
                    return Message.de_json(result, self)
        except Exception as exc:
            logger.warning("Rich Message send preparation failed (%s); using PTB", type(exc).__name__)
        try:
            markup = bound.arguments.get("reply_markup") if bound else kwargs.get("reply_markup")
            markup = _fallback_keyboard(markup, str(text or ""), _is_private_chat(chat_id))
            forwarded_args, forwarded_kwargs = _fallback_call(
                Bot.send_message, (chat_id, text), args, kwargs, markup
            )
            return await super().send_message(chat_id, text, *forwarded_args, **forwarded_kwargs)
        except Exception as exc:
            logger.warning("PTB send fallback keyboard merge failed (%s): %s", type(exc).__name__, exc)
            return await super().send_message(chat_id, text, *args, **kwargs)

    async def edit_message_text(self, text, *args, **kwargs):
        bound = None
        try:
            bound = inspect.signature(Bot.edit_message_text).bind(self, text, *args, **kwargs)
            bound.apply_defaults()
            params = bound.arguments
            markup = params.get("reply_markup")
            private_chat = _is_private_chat(params.get("chat_id"))
            rich_html = render_rich_card(
                text, params.get("parse_mode"), markup, private_chat=private_chat
            )
            if rich_html is not None:
                payload = {
                    "rich_message": {"html": rich_html},
                    "chat_id": params.get("chat_id"),
                    "message_id": params.get("message_id"),
                    "inline_message_id": params.get("inline_message_id"),
                }
                _set_if_present(payload, "business_connection_id", params.get("business_connection_id"))
                # Telegram requires either a chat/message pair or inline id.
                if payload.get("chat_id") is None:
                    payload.pop("chat_id", None)
                if payload.get("message_id") is None:
                    payload.pop("message_id", None)
                if payload.get("inline_message_id") is None:
                    payload.pop("inline_message_id", None)
                api_kwargs = params.get("api_kwargs") or {}
                payload.update(api_kwargs)
                result = await _try_bot_api(self.token, "editMessageText", payload)
                if result is not None:
                    return Message.de_json(result, self) if isinstance(result, dict) else result
        except Exception as exc:
            logger.warning("Rich Message edit preparation failed (%s); using PTB", type(exc).__name__)
        try:
            params = bound.arguments if bound else {}
            markup = params.get("reply_markup", kwargs.get("reply_markup"))
            markup = _fallback_keyboard(
                markup, str(text or ""), _is_private_chat(params.get("chat_id", kwargs.get("chat_id")))
            )
            forwarded_args, forwarded_kwargs = _fallback_call(
                Bot.edit_message_text, (text,), args, kwargs, markup
            )
            return await super().edit_message_text(text, *forwarded_args, **forwarded_kwargs)
        except Exception as exc:
            logger.warning("PTB edit fallback keyboard merge failed (%s): %s", type(exc).__name__, exc)
            return await super().edit_message_text(text, *args, **kwargs)
