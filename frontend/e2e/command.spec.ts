import { expect, test } from '@playwright/test'

test('fleet command centre shows labelled simulated positions and accepts a manual one', async ({ page }) => {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(e.message))
  await page.goto('/login')
  await page.getByLabel('Username or email').fill(process.env.E2E_USERNAME!)
  await page.getByLabel('Password', { exact: true }).fill(process.env.E2E_PASSWORD!)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { name: 'Operations Overview' })).toBeVisible()

  // The public search service is replaced so the test needs no internet.
  await page.route('https://photon.komoot.io/**', (route) =>
    route.fulfill({ json: { features: [{ geometry: { coordinates: [36.82, -1.29] }, properties: { name: 'Test Depot', city: 'Nairobi' } }] } }),
  )
  await page.goto('/fleet-map')
  await expect(page.getByRole('heading', { name: 'Fleet Command Centre' })).toBeVisible()
  await expect(page.getByText('Simulated positions.')).toBeVisible()
  await expect(page.getByRole('region', { name: 'Fleet map' }).locator('canvas')).toBeVisible()
  await expect(page.locator('.fleet-site').first()).toBeAttached()

  await page.getByRole('searchbox', { name: 'Search places' }).fill('depot')
  await page.getByRole('button', { name: /Test Depot/ }).click()
  await expect(page.locator('.maplibregl-popup')).toContainText('Nairobi')
  await page.getByRole('button', { name: 'Clear search' }).click()

  await page.getByRole('searchbox', { name: 'Search vehicles' }).fill('KDB 118M')
  await page.getByRole('button', { name: /KDB 118M.*·/ }).first().click()
  await expect(page.getByRole('heading', { name: 'KDB 118M' })).toBeVisible()

  await page.getByRole('button', { name: 'Record position' }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('Latitude').fill('-0.3031')
  await dialog.getByLabel('Longitude').fill('36.08')
  await dialog.getByRole('button', { name: 'Save position' }).click()
  await expect(dialog).toBeHidden()
  await expect(page.getByText('Entered manually')).toBeVisible()

  await page.getByRole('link', { name: 'Open vehicle profile →' }).click()
  await expect(page.getByRole('heading', { name: 'Location history' })).toBeVisible()
  expect(errors).toEqual([])
})
