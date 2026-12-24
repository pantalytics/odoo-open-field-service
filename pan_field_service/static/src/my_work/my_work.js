import { registry } from "@web/core/registry";
import { KanbanRenderer } from "@web/views/kanban/kanban_renderer";
import { kanbanView } from "@web/views/kanban/kanban_view";

// Work without a time comes after the planned work, under its own heading.
export class MyWorkRenderer extends KanbanRenderer {
    static template = "pan_field_service.MyWorkRenderer";

    get firstNotPlanned() {
        const { isGrouped, records } = this.props.list;
        return isGrouped ? undefined : records.find((r) => !r.data.scheduled_date_start);
    }
}

registry.category("views").add("pan_my_work", { ...kanbanView, Renderer: MyWorkRenderer });
