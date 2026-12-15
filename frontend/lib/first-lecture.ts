/** Teacher First Lecture Time for a day (DOC-20261212 §5). */

export interface FirstLectureDay {
  date: string; // yyyy-mm-dd
  regular_time: string | null; // the timetable's first lecture, HH:MM
  set_time: string | null; // set by the teacher, HH:MM
  effective_time: string | null; // what the day is judged against
  reason: string | null;
  set_at: string | null;
  can_change: boolean;
}

export interface MyFirstLecture {
  today: string;
  upcoming: FirstLectureDay[];
  past: FirstLectureDay[];
}

export const FIRST_LECTURE_REASON_MAX = 300;

/** Client-side check before saving; the server re-validates (incl. the
 * "today's first lecture already passed" lock). */
export function validateFirstLecture(
  input: { date: string; time: string },
  today: string,
  nowHHMM: string,
): string | null {
  if (!/^\d{2}:\d{2}$/.test(input.time)) return "Enter the first lecture time.";
  if (input.date < today) return "That day is over.";
  if (input.date === today && input.time <= nowHHMM) return "Pick a time later than now for today.";
  return null;
}
