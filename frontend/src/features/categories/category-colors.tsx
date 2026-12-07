import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react"
import { categoryColor as legacyColor } from "@/lib/category-color"
import { ledgerTaxonomy, type LedgerCategory } from "@/lib/ledger-api"

interface CategoryColors {
  categories: readonly LedgerCategory[]
  colorOf: (name: string) => string
  reload: () => void
}

const Context = createContext<CategoryColors>({
  categories: [],
  colorOf: legacyColor,
  reload: () => undefined,
})

// One server-owned color per category, shared by the chart, lists and pickers.
// Until the taxonomy loads (or if it cannot), the old name-derived color keeps
// every surface readable.
export function CategoryColorsProvider({ children }: { children: ReactNode }) {
  const [categories, setCategories] = useState<readonly LedgerCategory[]>([])
  const [version, setVersion] = useState(0)
  useEffect(() => {
    let active = true
    ledgerTaxonomy()
      .then((value) => {
        if (active) setCategories(value.categories)
      })
      .catch(() => undefined)
    return () => {
      active = false
    }
  }, [version])
  const reload = useCallback(() => setVersion((value) => value + 1), [])
  const value = useMemo<CategoryColors>(() => {
    const byName = new Map(categories.map((item) => [item.name, item.color]))
    return {
      categories,
      colorOf: (name) => byName.get(name) ?? legacyColor(name),
      reload,
    }
  }, [categories, reload])
  return <Context.Provider value={value}>{children}</Context.Provider>
}

export function useCategoryColors() {
  return useContext(Context)
}

export function useCategoryOptions(names: readonly string[]) {
  const { colorOf } = useCategoryColors()
  return useMemo(
    () =>
      names.map((name) => ({ value: name, label: name, color: colorOf(name) })),
    [names, colorOf]
  )
}
