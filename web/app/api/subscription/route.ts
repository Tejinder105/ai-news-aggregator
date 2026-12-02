import { after, NextResponse } from "next/server";
import type { NextRequest } from "next/server";
import { readEmail, readPreferences } from "../../../lib/contract";
import { sendSubscriptionLink, subscriptionMailFailure } from "../../../lib/mail";
import { permitsSubscriptionRequest, publicOrigin } from "../../../lib/settings";
import {
  changeSubscription, redeemLink, requestLink, sessionCookie, sessionMaxAge,
} from "../../../lib/subscriptions";

export async function POST(request: NextRequest) {
  const origin = publicOrigin();
  function go(path: string) {
    const response = NextResponse.redirect(new URL(path, origin), 303);
    response.headers.set("Cache-Control", "no-store");
    return response;
  }
  function setSession(response: NextResponse, token?: string) {
    response.cookies.set(sessionCookie, token ?? "", {
      httpOnly: true, sameSite: "lax", secure: origin.protocol === "https:",
      path: "/", maxAge: token ? sessionMaxAge : 0,
    });
    return response;
  }

  if (request.headers.get("origin") !== origin.origin) {
    return new NextResponse("Request origin is invalid.", { status: 403 });
  }
  if (!/^application\/x-www-form-urlencoded(?:\s*;|$)/i.test(request.headers.get("content-type") ?? "")) {
    return new NextResponse("Unsupported form encoding.", { status: 415 });
  }
  const reader = request.body?.getReader();
  if (!reader) return new NextResponse("Missing form.", { status: 400 });
  const decoder = new TextDecoder();
  let body = "";
  let size = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.byteLength;
    if (size > 8192) {
      await reader.cancel();
      return new NextResponse("Form is too large.", { status: 413 });
    }
    body += decoder.decode(value, { stream: true });
  }
  const form = new FormData();
  for (const [key, value] of new URLSearchParams(body + decoder.decode())) form.append(key, value);
  const action = form.get("action");

  try {
    if (action === "signup" || action === "request-management") {
      const email = readEmail(form);
      const draft = action === "signup" ? readPreferences(form) : null;
      const page = action === "signup" ? "/" : "/manage";
      if (!email || (action === "signup" && !draft)) return go(page + "?notice=invalid");
      if (!permitsSubscriptionRequest(email)) {
        console.info("Subscription email skipped by portal signup policy", { action });
        return go(page + "?notice=sent");
      }
      const link = await requestLink(email, draft);
      const staging = process.env.PORTAL_SIGNUP_MODE === "staging";
      if (!link) {
        if (staging) console.info("Subscription email skipped because no link was issued", { action });
        return go(page + "?notice=sent");
      }
      after(async () => {
        try {
          await sendSubscriptionLink(email, link.purpose, link.token);
          if (staging) console.info("Subscription email accepted by mail provider", { purpose: link.purpose });
        } catch (error) {
          console.error("Subscription email could not be delivered", subscriptionMailFailure(error));
        }
      });
      return go(page + "?notice=sent");
    }
    if (action === "redeem") {
      const token = form.get("token");
      const purpose = form.get("purpose");
      if (typeof token !== "string" || (purpose !== "confirm" && purpose !== "manage" && purpose !== "unsubscribe")) {
        return go("/manage?notice=expired");
      }
      const result = await redeemLink(token, purpose);
      if (!result) return go("/manage?notice=expired");
      if (result.session) return setSession(go("/preferences"), result.session);
      if (purpose === "unsubscribe") return go("/manage?notice=unsubscribed");
      return go("/?notice=confirmed");
    }
    const token = request.cookies.get(sessionCookie)?.value;
    if (action === "save") {
      const preferences = readPreferences(form);
      if (!preferences) return go("/preferences?notice=invalid");
      if (await changeSubscription(token, preferences)) return go("/preferences?notice=saved");
      return setSession(go("/manage?notice=expired"));
    }
    if (action === "unsubscribe" || action === "signout") {
      const changed = await changeSubscription(token, action);
      const notice = changed ? (action === "unsubscribe" ? "?notice=unsubscribed" : "") : "?notice=expired";
      return setSession(go("/manage" + notice));
    }
    return new NextResponse("Unknown action.", { status: 400 });
  } catch {
    console.error("Subscription request could not be completed");
    const fallback = action === "signup" ? "/" : action === "save" || action === "unsubscribe" ? "/preferences" : "/manage";
    return go(fallback + "?notice=unavailable");
  }
}
