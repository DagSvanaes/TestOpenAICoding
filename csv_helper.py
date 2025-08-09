import csv
import os
from typing import Type, Any, get_type_hints, List, Dict, Tuple, Union, Generic, TypeVar, Iterable

class CsvHelper:
    """
    CsvHelper provides static methods for serializing Python objects to CSV and
    deserializing them back into object instances, with error handling.
    Each method returns success (bool) and error_message (str). For read, a third return value is the list of objects.

    Supports:
      - write_list_of_objects_to_csv: write objects to CSV.
      - read_list_of_objects_from_csv: read objects from CSV.
      - append_object_to_csv: append a single object to CSV.
      - file_exists: check if a file exists.

    Objects may define private fields (prefix `_`) excluded from CSV I/O.
    Column order follows class-level annotation order.
    """

    @staticmethod
    def write_list_of_objects_to_csv(
        objs: List[Any],
        csv_path: str,
        cls: Type[Any] = None
    ) -> Tuple[bool, str]:
        """
        Write a list of objects to CSV, flattening list/tuple fields.
        Handles None by writing empty cells. Only annotated, public fields are included.

        If objs is empty, writes only the header row. In that case:
          - `cls` is required, and
          - we instantiate a dummy `cls()` and use its current list field lengths
            to define `<field>_0.._<field>_{n-1}` columns.
        """
        try:
            if not objs:
                if cls is None:
                    return False, "Empty list provided and `cls` is None; cannot infer header."
                try:
                    dummy = cls()  # assumes no-arg ctor prepares list fields with correct lengths
                except Exception as e:
                    return False, f"Failed to instantiate dummy '{cls.__name__}()' for header: {e}"

                hints = get_type_hints(cls)
                public_names = [n for n in hints.keys() if not n.startswith("_")]

                headers: List[str] = []
                for name in public_names:
                    typ = hints[name]
                    origin = getattr(typ, "__origin__", None)
                    if origin in (list, tuple):
                        seq = getattr(dummy, name, None)
                        length = len(seq or [])
                        headers.append(f"{name}_length")
                        for i in range(length):
                            headers.append(f"{name}_{i}")
                    else:
                        headers.append(name)

                with open(csv_path, "w", newline="", encoding="utf-8") as f:
                    writer = csv.writer(f)
                    writer.writerow(headers)
                return True, ""

            # Non-empty case
            first = objs[0]
            cls = type(first)
            annotations = list(get_type_hints(cls).keys())
            public_names = [n for n in annotations if not n.startswith("_")]

            list_fields: Dict[str, int] = {}
            headers: List[str] = []
            for name in public_names:
                val = getattr(first, name, None)
                if isinstance(val, (list, tuple)):
                    length = len(val)
                    list_fields[name] = length
                    headers.append(f"{name}_length")
                    for i in range(length):
                        headers.append(f"{name}_{i}")
                else:
                    headers.append(name)

            with open(csv_path, "w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(headers)
                for obj in objs:
                    row: List[Any] = []
                    for name in public_names:
                        val = getattr(obj, name, None)
                        if name in list_fields:
                            length = len(val) if val is not None else 0
                            row.append(length)
                            for i in range(list_fields[name]):
                                item = val[i] if (val is not None and i < len(val)) else None
                                row.append(item if item is not None else "")
                        else:
                            row.append(val if val is not None else "")
                    writer.writerow(row)

            return True, ""
        except Exception as e:
            return False, str(e)

    @staticmethod
    def read_list_of_objects_from_csv(cls: Type[Any], csv_path: str) -> Tuple[bool, str, List[Any]]:
        """
        Read a CSV into instances of cls, reassembling flattened list fields.
        Interprets empty or invalid cells as None. Only annotated, public fields are read.

        Returns:
            success (bool), error_message (str), results (list of cls instances)
        """
        results: List[Any] = []
        try:
            hints = get_type_hints(cls)
            public_hints: Dict[str, Any] = {n: t for n, t in hints.items() if not n.startswith("_")}

            with open(csv_path, "r", newline="", encoding="utf-8") as f:
                reader = csv.DictReader(f)
                for raw in reader:
                    init_kwargs: Dict[str, Any] = {}
                    for field, typ in public_hints.items():
                        origin = getattr(typ, '__origin__', None)
                        is_list = origin in (list, tuple)
                        if is_list:
                            length = 0
                            try:
                                length = int(raw.get(f"{field}_length", '0') or 0)
                            except Exception:
                                length = 0
                            items: List[Any] = []
                            for i in range(length):
                                cell = raw.get(f"{field}_{i}", "")
                                if cell == "":
                                    items.append(None)
                                else:
                                    try:
                                        items.append(float(cell))
                                    except Exception:
                                        items.append(None)
                            init_kwargs[field] = items
                        else:
                            cell = raw.get(field, "")
                            if cell == "":
                                init_kwargs[field] = None
                            else:
                                # attempt conversion per type
                                if typ is int:
                                    try:
                                        init_kwargs[field] = int(cell)
                                    except Exception:
                                        init_kwargs[field] = None
                                elif typ is float:
                                    try:
                                        init_kwargs[field] = float(cell)
                                    except Exception:
                                        init_kwargs[field] = None
                                elif getattr(typ, '__origin__', None) is Union and type(None) in typ.__args__:
                                    # Optional[...] type
                                    inner = [arg for arg in typ.__args__ if arg is not type(None)][0]
                                    try:
                                        init_kwargs[field] = inner(cell)  # e.g., str
                                    except Exception:
                                        init_kwargs[field] = None
                                else:
                                    init_kwargs[field] = cell
                    obj = cls.__new__(cls)
                    for field, val in init_kwargs.items():
                        setattr(obj, field, val)
                    results.append(obj)

            return True, "", results
        except Exception as e:
            return False, str(e), []

    @staticmethod
    def append_object_to_csv(obj: Any, csv_path: str) -> Tuple[bool, str]:
        """
        Append a single object to an existing CSV, creating it with header if missing.
        """
        try:
            if not os.path.exists(csv_path) or os.path.getsize(csv_path) == 0:
                return CsvHelper.write_list_of_objects_to_csv([], csv_path, cls=type(obj))

            cls = type(obj)
            annotations = list(get_type_hints(cls).keys())
            public_names = [n for n in annotations if not n.startswith("_")]
            list_fields: Dict[str, int] = {}
            for name in public_names:
                val = getattr(obj, name, None)
                if isinstance(val, (list, tuple)):
                    list_fields[name] = len(val or [])

            row: List[Any] = []
            for name in public_names:
                val = getattr(obj, name, None)
                if name in list_fields:
                    length = len(val) if val is not None else 0
                    row.append(length)
                    for i in range(length):
                        item = val[i]
                        row.append(item if item is not None else "")
                else:
                    row.append(val if val is not None else "")

            with open(csv_path, "a", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(row)

            return True, ""
        except Exception as e:
            return False, str(e)

    @staticmethod
    def file_exists(csv_path: str) -> Tuple[bool, str, bool]:
        """
        Check if a CSV file exists at the given path.

        Returns:
            success (bool), error_message (str), file_exists (bool)
        """
        try:
            exists = os.path.exists(csv_path) and os.path.isfile(csv_path)
            return True, "", exists
        except Exception as e:
            return False, str(e), False


T = TypeVar("T")

class Csv_Serialized_List(list, Generic[T]):
    """
    A list that stays serialized to a CSV file via CsvHelper.

    On construction:
      - If the file exists, loads its content into the list.
      - If it does not exist, creates it with a header row based on a dummy `cls()`.

    Append/extend:
      - Persist to CSV first, then add to in-memory list.
    """
    def __init__(self, obj_cls: Type[T], csv_filename: str):
        super().__init__()
        self._obj_cls: Type[T] = obj_cls
        self._csv_filename: str = csv_filename

        ok, err, exists = CsvHelper.file_exists(self._csv_filename)
        if not ok:
            raise IOError(f"Unable to check file existence for '{self._csv_filename}': {err}")

        if not exists or os.path.getsize(self._csv_filename) == 0:
            ok, err = CsvHelper.write_list_of_objects_to_csv([], self._csv_filename, cls=self._obj_cls)
            if not ok:
                raise IOError(f"Failed to create CSV header '{self._csv_filename}': {err}")

        ok, err, objs = CsvHelper.read_list_of_objects_from_csv(self._obj_cls, self._csv_filename)
        if not ok:
            raise IOError(f"Failed to read CSV '{self._csv_filename}': {err}")
        super().extend(objs)

    @property
    def csv_filename(self) -> str:
        return self._csv_filename

    @property
    def obj_cls(self) -> Type[T]:
        return self._obj_cls

    def append(self, element: T) -> None:
        ok, err = CsvHelper.append_object_to_csv(element, self._csv_filename)
        if not ok:
            raise IOError(f"Failed to append to CSV '{self._csv_filename}': {err}")
        super().append(element)

    def extend(self, elements: Iterable[T]) -> None:
        for el in elements:
            self.append(el)


# ─── Sample domain class & specialized serialized list ──────────────────────────

from typing import Optional

class Revenue:
    year: Optional[int]
    revenues: List[Optional[float]]
    _note: str

    def __init__(self, year: Optional[int] = None, revenues: List[Optional[float]] = None, note: str = ""):
        # Default to a 4-slot revenue vector so a dummy Revenue() defines 4 list columns
        self.year = year
        self.revenues = revenues or [None, None, None, None]
        self._note = note

    def __eq__(self, other: Any) -> bool:
        return (
            isinstance(other, Revenue) and
            self.year == other.year and
            self.revenues == other.revenues
        )

class Csv_Serialized_Revenue_List(Csv_Serialized_List[Revenue]):
    def __init__(self, csv_filename: str):
        super().__init__(Revenue, csv_filename)


# ─── Unit Tests ─────────────────────────────────────────────────────────────────
import unittest
import tempfile

class TestCsvHelper(unittest.TestCase):
    def setUp(self):
        self.tempfile = tempfile.NamedTemporaryFile(delete=False, suffix=".csv")
        self.csv_path = self.tempfile.name
        self.tempfile.close()

        self.data = [
            Revenue(2022, [10.0, None, 30.2, 40.3], "Q1"),
            Revenue(None, [None, 21.1, 31.2, None], "Q2"),
        ]

    def tearDown(self):
        if os.path.exists(self.csv_path):
            os.remove(self.csv_path)

    def test_write_and_read(self):
        success, err = CsvHelper.write_list_of_objects_to_csv(self.data, self.csv_path)
        self.assertTrue(success, err)
        success, err, loaded = CsvHelper.read_list_of_objects_from_csv(Revenue, self.csv_path)
        self.assertTrue(success, err)
        self.assertEqual(loaded, self.data)

    def test_append(self):
        success, err = CsvHelper.write_list_of_objects_to_csv(self.data, self.csv_path)
        self.assertTrue(success, err)
        new_obj = Revenue(2024, [12.0, None, 32.2, None], "Q3")
        success, err = CsvHelper.append_object_to_csv(new_obj, self.csv_path)
        self.assertTrue(success, err)
        success, err, loaded = CsvHelper.read_list_of_objects_from_csv(Revenue, self.csv_path)
        self.assertEqual(loaded, self.data + [new_obj])

    def test_file_exists(self):
        success, err, exists = CsvHelper.file_exists(self.csv_path)
        self.assertTrue(success, err)
        self.assertTrue(exists)

    def test_file_not_exists(self):
        missing_path = self.csv_path + ".missing"
        success, err, exists = CsvHelper.file_exists(missing_path)
        self.assertTrue(success, err)
        self.assertFalse(exists)

    def test_invalid_conversion(self):
        invalid_obj = Revenue("text", ["text", 20.1, 30.2, 40.3], "QInv")
        success, err = CsvHelper.write_list_of_objects_to_csv([invalid_obj], self.csv_path)
        self.assertTrue(success, err)
        success, err, loaded = CsvHelper.read_list_of_objects_from_csv(Revenue, self.csv_path)
        self.assertTrue(success, err)
        self.assertIsNone(loaded[0].year)
        self.assertIsNone(loaded[0].revenues[0])
        self.assertEqual(loaded[0].revenues[1:], [20.1, 30.2, 40.3])


class TestCsvSerializedList(unittest.TestCase):
    def setUp(self):
        tf = tempfile.NamedTemporaryFile(delete=False, suffix=".csv")
        self.csv_path = tf.name
        tf.close()
        if os.path.exists(self.csv_path):
            os.remove(self.csv_path)

    def tearDown(self):
        if os.path.exists(self.csv_path):
            os.remove(self.csv_path)

    def test_init_when_file_missing(self):
        lst = Csv_Serialized_Revenue_List(self.csv_path)
        self.assertEqual(len(lst), 0)
        ok, _, exists = CsvHelper.file_exists(self.csv_path)
        self.assertTrue(ok)
        self.assertTrue(exists)

    def test_append_persists_and_in_memory(self):
        lst = Csv_Serialized_Revenue_List(self.csv_path)
        item = Revenue(2023, [1.0, None, 3.5, 4.5], "Qx")
        lst.append(item)
        self.assertEqual(lst[0], item)
        ok, _, loaded = CsvHelper.read_list_of_objects_from_csv(Revenue, self.csv_path)
        self.assertTrue(ok)
        self.assertEqual(loaded, [item])

    def test_extend_and_reload(self):
        lst = Csv_Serialized_Revenue_List(self.csv_path)
        a = Revenue(2022, [10.0, None, 30.2, 40.3], "Q1")
        b = Revenue(None, [None, 21.1, 31.2, None], "Q2")
        lst.extend([a, b])
        lst2 = Csv_Serialized_Revenue_List(self.csv_path)
        self.assertEqual(list(lst2), [a, b])

    def test_preexisting_file_loads(self):
        a = Revenue(2021, [5.0, 6.0, None, None], "Q1")
        b = Revenue(2022, [7.5, None, 9.0, None], "Q2")
        CsvHelper.write_list_of_objects_to_csv([a, b], self.csv_path)
        lst = Csv_Serialized_Revenue_List(self.csv_path)
        self.assertEqual(list(lst), [a, b])
        c = Revenue(2023, [1.1, 2.2, 3.3, 4.4], "Q3")
        lst.append(c)
        ok, _, loaded = CsvHelper.read_list_of_objects_from_csv(Revenue, self.csv_path)
        self.assertTrue(ok)
        self.assertEqual(loaded, [a, b, c])


if __name__ == '__main__':
    unittest.main()
