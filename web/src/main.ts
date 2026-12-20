import { accuracyPage } from "./accuracy";
import { nowPage } from "./now";

const page = document.getElementById("now") ? nowPage : document.getElementById("accuracy") ? accuracyPage : null;
page?.().catch((error) => {
  console.error(error);
  const notice = document.getElementById("stale")!;
  notice.textContent = "Some data could not be loaded. Please try again shortly, or visit weather.gov for the forecast.";
  notice.hidden = false;
});
