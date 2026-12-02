import { database } from "../../../lib/db";

export const dynamic = "force-dynamic";

export async function GET() {
  try {
    const result = await database().query("SELECT 1 FROM schema_migrations WHERE version = 4");
    if (result.rowCount !== 1) throw new Error("Required schema revision is missing");
    return new Response("ok", { headers: { "Cache-Control": "no-store" } });
  } catch {
    return new Response("unavailable", { status: 503, headers: { "Cache-Control": "no-store" } });
  }
}
