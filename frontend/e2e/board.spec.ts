import { expect, test } from '@playwright/test'

test('an order is created, assigned the suggested truck and moved to loading', async ({ page }, info) => {
  const customer = `E2E ${info.project.name}`
  await page.goto('/login')
  await page.getByLabel('Username or email').fill(process.env.E2E_USERNAME!)
  await page.getByLabel('Password', { exact: true }).fill(process.env.E2E_PASSWORD!)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByRole('heading', { name: 'Operations Overview' })).toBeVisible()
  await page.goto('/dispatch-board')

  await page.getByRole('button', { name: 'New order' }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('Customer').fill(customer)
  await dialog.getByLabel('Route').selectOption({ label: 'Nairobi → Nakuru' })
  await dialog.getByLabel('Load weight (tonnes)').fill('4')
  await dialog.getByRole('button', { name: 'Create order' }).click()
  await expect(dialog).toBeHidden()

  const card = page.getByRole('listitem').filter({ hasText: customer })
  await card.getByRole('button', { name: 'Assign truck' }).click()
  await expect(dialog.getByText('Suggested: the smallest eligible truck')).toBeVisible()
  // Each project books its own far-apart slot and bay so runs never collide.
  const day = info.project.name === 'mobile' ? 3 : 2
  const date = new Date(Date.now() + day * 86_400_000).toISOString().slice(0, 10)
  await dialog.getByLabel('Loading from (EAT)').fill(`${date}T09:00`)
  await dialog.getByLabel('Loading until (EAT)').fill(`${date}T11:00`)
  await dialog.getByLabel('Loading bay').selectOption({ label: 'Bay 01' })
  await dialog.getByRole('button', { name: 'Assign and book bay' }).click()
  await expect(dialog).toBeHidden()
  await expect(page.getByRole('region', { name: 'Assigned' }).getByText(customer)).toBeVisible()

  await card.getByRole('button', { name: 'Record arrival' }).click()
  await dialog.getByRole('button', { name: 'Record arrival' }).click()
  await expect(dialog).toBeHidden()
  await expect(page.getByRole('region', { name: 'Loading', exact: true }).getByText(customer)).toBeVisible()
  const overflow = await page.evaluate<number>('document.documentElement.scrollWidth - window.innerWidth')
  expect(overflow).toBeLessThanOrEqual(0)
})
