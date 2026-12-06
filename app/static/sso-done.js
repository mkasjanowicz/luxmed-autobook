"use strict";

const next = new URLSearchParams(location.search).get("next") || "/";
const safe = next.startsWith("/") && !next.startsWith("//") && !next.includes("\\");
location.replace(safe ? next : "/");
