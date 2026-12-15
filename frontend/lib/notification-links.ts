/** Where an in-app notification leads when clicked (null = nowhere). */
export function notificationHref(n: { record_type: string | null; record_id: string | null }): string | null {
  switch (n.record_type) {
    case "ptm_report":
      return n.record_id ? `/performance/ptm/${n.record_id}` : "/performance/ptm";
    case "ptm_reports":
    case "ptm_request":
    case "perf_job":
      return "/performance/ptm";
    case "late_arrival":
      return "/home#upcoming-absences";
    case "leave_request":
      return "/leave-requests";
    case "fine_decision":
      return "/my-day/attendance";
    case "first_lecture":
      return "/attendance";
    case "matrix":
      return n.record_id ? `/performance/matrix/${n.record_id}` : "/performance/matrix";
    default:
      return null;
  }
}
