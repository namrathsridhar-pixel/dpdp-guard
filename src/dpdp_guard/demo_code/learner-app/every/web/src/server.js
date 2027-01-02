// Every call to a server goes through here, so an error looks the same on every page.
export async function read(answer) {
  if (answer.status === 401) {
    window.location.assign("/sign-in");
    return null;
  }
  if (!answer.ok) {
    throw new Error("This did not work. Try again in a minute.");
  }
  return answer.json();
}

export function asJson(method, body) {
  return {
    method,
    credentials: "same-origin",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
}
