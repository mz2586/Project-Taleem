// Answer whatever item is on screen through the real controls (ITEM_INTERACTION_CONTRACT.md):
// choose, fill, order, match and sort. The answer does not need to be right — the suite proves
// the journey, not the child's knowledge — only to fit the item, so the server grades it.
import type { Locator, Page } from "@playwright/test";

import { t, tap } from "./fixtures";

export interface ItemScreen {
  /** The accessible name of a choose item's option group. */
  chooseGroup: string;
  /** The submit button of fill / order / match / sort items (and of choose, if `chooseSubmits`). */
  submitLabel: string;
  /** True when a choose option needs the submit button too (unit checks); false = tap answers. */
  chooseSubmits: boolean;
}

async function visible(locator: Locator): Promise<boolean> {
  return locator.first().isVisible();
}

/** Answer the item on screen. Returns false when no answerable item is visible. */
export async function answerItem(page: Page, screen: ItemScreen): Promise<boolean> {
  const submit = page.getByRole("button", { name: screen.submitLabel, exact: true });

  const choose = page.getByRole("group", { name: screen.chooseGroup, exact: true });
  if (await visible(choose)) {
    const option = choose.getByRole("button").or(choose.getByRole("radio")).first();
    if (!(await option.isEnabled())) return false;
    await tap(option);
    if (screen.chooseSubmits) await tap(submit);
    return true;
  }

  const fill = page.getByLabel(t("student.session.items.fillLabel"), { exact: true });
  if (await visible(fill)) {
    await fill.first().fill("3");
    await tap(submit);
    return true;
  }

  // Match / sort: tap an item, then a target, for every item; then submit.
  const matchTargets = page.getByRole("group", { name: t("student.session.items.matchTargets"), exact: true });
  const sortGroups = page.getByRole("group", { name: t("student.session.items.sortGroups"), exact: true });
  const pairTargets = (await visible(matchTargets)) ? matchTargets : (await visible(sortGroups)) ? sortGroups : null;
  if (pairTargets) {
    const isMatch = pairTargets === matchTargets;
    const items = page.getByRole("group", {
      name: isMatch ? t("student.session.items.matchItems") : t("student.session.items.sortCards"),
      exact: true,
    });
    const left = await items.getByRole("button").count();
    const right = await pairTargets.getByRole("button").count();
    for (let i = 0; i < left; i += 1) {
      await tap(items.getByRole("button").nth(i));
      await tap(pairTargets.getByRole("button").nth(i % Math.max(right, 1)));
      if (process.env.E2E_DEBUG_ITEMS) console.log("pair", i, await page.getByText(/ of \d+ done$/).first().innerText().catch(() => "?"), await items.getByRole("button").nth(i).getAttribute("aria-pressed"));
    }
    await tap(submit);
    return true;
  }

  // Order: tap every item once, in the order shown; then submit.
  const order = page.getByRole("group", { name: t("student.session.items.orderChoices"), exact: true });
  if (await visible(order)) {
    const count = await order.getByRole("button").count();
    for (let i = 0; i < count; i += 1) await tap(order.getByRole("button").nth(i));
    await tap(submit);
    return true;
  }
  return false;
}
