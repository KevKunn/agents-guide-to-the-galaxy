# Fix recipes (XAF Blazor, DevExpress 26.1)

Solutions that earlier sweeps (WwReportDb, WwCafDb, WwBscDb) shipped and tested. Before proposing a new fix, check here; base the brief's options on the recipe and note where it differs. All of these live in **product code or the app model**, not in a shared Core library, unless stated.

## R1. List columns of equal width (cut headers and values)

- `ViewController<ListView>`; in `OnViewControlsCreated` take `View.Editor as DxGridListEditor` and walk `GridDataColumnModels`.
- Skip invisible, grouped (`GroupIndex >= 0`) and banded (`View.Model.BandsLayout.Enable`) columns.
- Preferred width per column from:
  - the header caption (longest word; widen m/w/M/W; +24 px when sorted);
  - the member type (bool, date, enum, number compact; references are lookups, ≤ 180 px);
  - in `CollectionSourceDataAccessMode.Client`, up to 200 sampled display texts (HTML stripped); long texts ≥ 300 px.
- Set `Width` as a percent share and `MinWidth` from the content: the grid fills the width and scrolls sideways instead of cutting.
- Treat legacy model pixel widths as minimums.
- Do not drop columns to make a grid fit: Kevin's rule (WW projects) is that every grid keeps all its columns and scrolls sideways when they do not fit.
- **Never persist:** `DxGridListEditor.ModelSaving` restores the original `Width`/`MinWidth`, `ModelSaved` re-applies.
- Recompute when the column set changes (column chooser, "remove column"); check nested grids do not push a column out of view.
- Pure calculation class with unit tests. Reference: WwReportDb `GridColumnLayoutController` + `GridColumnLayout` (`ExplicitWidthIsMinimum: true`).
- Not a substitute: `DxGrid.AutoFitColumnWidths()` (menu item "Optimale Breite (alle Spalten)") has no default switch. Called after the first render it measures only rendered rows, gives percent widths to columns without a pixel width, does nothing with column virtualization and overrides user-dragged widths.
- Expect two or three tuning rounds; re-shoot every width finding after each.

## R2. Links in grid cells cut mid-word

```css
.dxbl-grid td.xaf-action:not(.sb-wrap-text) a.grid-cell-object-link { display:block; overflow:hidden; text-overflow:ellipsis; }
```
Add `white-space:nowrap` only for single-line grids. Never `overflow-wrap:anywhere` on grid cells (breaks words mid-word).

## R3. Tab strip too long in a detail view

`ViewController<DetailView>`: subscribe to `BlazorLayoutManager.ItemCreated` in `OnActivated` (unsubscribe in `OnDeactivated`); for `e.LayoutControlItem is DxFormLayoutTabPagesModel t` set `t.ScrollMode = TabsScrollMode.NoScroll`. Tabs wrap onto a second line.

## R4. One long caption widens the caption column of a whole group

- Blazor form layout gives every item of a group the width of its longest caption.
- In the app model: move the long-caption item (typically a checkbox) into its own `LayoutGroup`, or `ShowCaption="False"` / `CaptionLocation="Top"`, or shorten the caption.
- `TextAlignModeWeb="AlignLocal"` has no effect in Blazor.
- Auto-generated frame titled with the class name: `<LayoutGroup Id="<ClassName>" ShowCaption="False"/>` under `Main/SimpleEditors` in the app model.

## R5. Long page title pushes the header buttons out

```css
.header-right-side > div:has(> .view-caption-root), .view-caption-root > .xaf-caption-container { min-width:0 }
```

## R6. English or wrong DevExpress texts

- Grid, pivot, filter: subclass `DxLocalizationService`, override `GetString` with `DxBlazorStringId.*` / `DxBlazorPivotTableStringId.*`; register with `services.Replace(ServiceDescriptor.Scoped<IDxLocalizationService, …>())`. The siblings share a 28-key list.
- Report viewer: subclass `DxBlazorReportViewerLocalizerLocalizationService`, override `DxBlazorViewerStringId.*` / `DxBlazorReportViewerStringId.*`, replace **both** `IDxReportingLocalizationService` and `IDxViewerLocalizationService`. Hard-coded "(none)": a MutationObserver script on `input[placeholder="(none)"]`.
- Also: de-DE request localization, `<html lang="de">`, every `DevExpress.*.de` satellite package.
- TinyMCE: `language: 'de'` and `language_url` to a vendored `langs/de.js` (MIT, tinymce-i18n) in the editor's init.
- Leave English what the customer accepted as English (WW: theme names, filter builder "Advanced Mode", "Upload").

## R7. Missing or placeholder icons

- Check every `ImageName` against the SVG resources of `DevExpress.Images.v26.1.dll` (`SvgImages/...`).
- Reject WinForms raster names (`*_16x16`), the `TemplatesV2Images.` prefix, `BO_Unknown`.
- Set class icons of library classes in the app model (`<Class Name="…" ImageName="…"/>`), not in the library.

## R8. Masked "*******" content and base types in "New"

- Hide the group: `[Appearance(…, AppearanceItemType = "LayoutItem", Context = "DetailView", TargetItems = "<Group>", Visibility = ViewItemVisibility.Hide, Criteria = "!IsCurrentUserInRole('<AdminRole>')")]`.
- Base or technical types in the New menu: `NewObjectViewController.CollectDescendantTypes` → `e.Types.Remove(typeof(Base))`.
- Admin navigation for non-admins: a navigation controller hiding the group (no database update).
- Captions of security classes only take effect in the **app-level** `Model_de.xafml` (the security module's embedded diff wins over module-level captions).

## R9. Report fonts in Linux containers (DevExpress.Drawing.Skia)

- Install `fontconfig`, `fonts-liberation` (Arial/Times/Courier), `fonts-crosextra-carlito` (Calibri); alias them in `/etc/fonts/local.conf` (`<alias binding="same">`), `fc-cache -f`.
- Red Hat UBI 9 repositories have no Liberation package: commit the TTFs with their OFL text to the repo and `COPY` them into `/usr/share/fonts/` (WwCafDb `Source/Prod/Fonts/LiberationSans`).
- Inventory fonts in all layouts and stored report XML. Fonts without a metric clone (Lucida Sans Unicode, Segoe UI) fall back silently: wider text, reflow, other page counts. Lucida Sans Unicode is not free to put into an image.
- Decide per font: licence it into the image or move the layout (needs a version raise for predefined reports).
- Compare page counts Windows vs container.

## R10. Footer shows 2.0.0

`AboutInfoString` `{0:Version}` shows the host assembly version. Pass the release into the image build (`dotnet publish -p:VersionPrefix=${VERSION}`, `Directory.Build.props` deriving `AssemblyVersion`/`FileVersion`), or point the text at the assembly that carries the release version.

## R11. Sweep hygiene

- Back up the users' stored layouts (`ModelDifferenceAspect`) before; diff after (expect 0 changed). A width controller once leaked into them.
- Test fixes with a fresh user: a stored layout masks model fixes.
- Wait only for visible loading indicators.
- `site.css` selectors must beat the DevExpress specificity.
