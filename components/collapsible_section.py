
import dash_bootstrap_components as dbc
from dash import html


def collapsible_section(
    title,
    children,
    section_id,
    tooltip_text=None,
    header_id=None,
    heading_id=None,
    initially_open=True,
    className=None,
):
    """Render a collapsible section with an optional info tooltip."""

    if tooltip_text and not header_id:
        raise ValueError(
            "header_id is required when tooltip_text is provided"
        )

    # Build the heading
    heading_children = [
        html.Span(
            title,
            **({"id": heading_id} if heading_id else {}),
            className="collapsible-section-title",
        )
    ]

    tooltip = None

    if tooltip_text is not None:
        icon_id = f"{header_id}-info-icon"
        tooltip_id = f"{icon_id}-tooltip"

        heading_children.append(
            html.Span(
                html.I(
                    className="bi bi-info-circle-fill",
                    **{"aria-hidden": "true"},
                ),
                id=icon_id,
                className=(
                    "section-info-button collapsible-section-info"
                ),
                role="img",
                tabIndex=0,
                **{
                    "aria-label": f"More information about {title}",
                    "aria-describedby": tooltip_id,
                },
            )
        )

        tooltip = dbc.Tooltip(
            tooltip_text,
            target=icon_id,
            id=tooltip_id,
        )

    # Build section content
    section_children = [
        html.Summary(
            heading_children,
            className="collapsible-section-summary",
        ),
        html.Div(
            children,
            className="collapsible-section-content",
        ),
    ]

    if tooltip is not None:
        section_children.append(tooltip)

    classes = ["section-card", "collapsible-section"]

    if className:
        classes.extend(className.split())

    return html.Details(
        section_children,
        id=section_id,
        open=initially_open,
        className=" ".join(dict.fromkeys(classes)),
    )
