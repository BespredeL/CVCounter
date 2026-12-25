# -*- coding: utf-8 -*-
# ! python3

# Developed by: Aleksandr Kireev
# Website: https://bespredel.name

import json
from contextlib import contextmanager
from datetime import datetime
from typing import Any, Iterator, Optional, Tuple

from sqlalchemy import create_engine, event, func, inspect as sa_inspect, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from system.utils.logger import Logger
from system.db.models.base_model import Base
from system.db.models.cvcounter import CVCounter


class DatabaseManager:

    def __init__(self, uri: str, prefix: str = ''):
        """
        Database manager using SQLAlchemy.

        Args:
            uri (str): Database connection URL.
            prefix (str, optional): Table prefix. Defaults to ''.
        """
        self.__logger: Logger = Logger()
        try:
            connect_args = {}
            engine_kwargs: dict[str, Any] = {}

            is_sqlite = uri.startswith('sqlite')
            if is_sqlite:
                connect_args['timeout'] = 15
            else:
                engine_kwargs['pool_pre_ping'] = True
                engine_kwargs['pool_recycle'] = 1800

            self.__engine: any = create_engine(uri, connect_args=connect_args, **engine_kwargs)
            self.__prefix: str = prefix
            self.__sessionmaker: any = sessionmaker(bind=self.__engine, expire_on_commit=False)
            from threading import Lock
            self.__write_lock: Lock = Lock()

            if is_sqlite:
                @event.listens_for(self.__engine, "connect")
                def _set_sqlite_pragmas(dbapi_connection, connection_record):
                    try:
                        cursor = dbapi_connection.cursor()
                        cursor.execute("PRAGMA busy_timeout = 15000;")
                        cursor.execute("PRAGMA journal_mode = WAL;")
                        cursor.execute("PRAGMA synchronous = NORMAL;")
                        cursor.execute("PRAGMA foreign_keys = ON;")
                        cursor.close()
                    except Exception as pragma_err:
                        self.__logger.warning(f"Could not configure SQLite pragmas: {pragma_err}")

                try:
                    with self.__engine.connect() as conn:
                        conn.execute(text("PRAGMA journal_mode=WAL;"))
                except Exception as wal_err:
                    self.__logger.warning(f"Could not enable WAL mode: {wal_err}")

            # Create tables if they don't exist yet
            Base.metadata.create_all(self.__engine)
        except SQLAlchemyError as error:
            self.__logger.error(str(error))
            self.__logger.log_exception()
            raise

    def create_session(self) -> Session:
        """
        Creates and returns a new session.

        Returns:
            Session: A new SQLAlchemy session.
        """
        return self.__sessionmaker()

    def create_extension_tables(self, tables: list[Any] | None = None) -> None:
        """
        Create tables registered by enabled extensions on the main database.

        Safe and idempotent for SQLite, PostgreSQL, and MySQL.
        """
        with self.__write_lock:
            Base.metadata.create_all(self.__engine, tables=tables)

    def acquire_write_lock(self):
        """Return the process-wide SQLite/DB write lock for extension writes."""
        return self.__write_lock

    @contextmanager
    def session_scope(self) -> Iterator[Session]:
        """
        Provide a transactional scope around a series of operations.
        Automatically commits on successful exit or rolls back on exception,
        and always ensures the session is closed.

        Returns:
            Iterator[Session]: A context manager for the session.
        """
        session: Session = self.create_session()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    @staticmethod
    def _parse_json(value: Optional[str], default: Any = None) -> Any:
        """
        Safely parse JSON string, returning default if invalid or empty.

        Args:
            value (Optional[str]): The value to parse.
            default (Any): The default value to return if the value is invalid or empty.

        Returns:
            Any: The parsed value.
        """
        if not value:
            return default
        try:
            return json.loads(value)
        except (ValueError, TypeError):
            return default

    @staticmethod
    def _serialize_json(value: Any) -> Optional[str]:
        """
        Serialize data structure to JSON string, or None if value is None.

        Args:
            value (Any): The value to serialize.

        Returns:
            Optional[str]: The serialized value.
        """
        if value is None:
            return None
        return json.dumps(value)

    @staticmethod
    def _serialize_class_counts(class_counts: Optional[list | dict] = None) -> str | None:
        """
        Serialize class counts for Text storage.
        
        Args:
            class_counts (Optional[list | dict], optional): The class counts. Defaults to None.

        Returns:
            str | None: The serialized class counts.
        """
        if class_counts is None:
            return None
        return json.dumps(class_counts)

    def save_result(self, location: str, total_count: int = 0, source_count: int = 0, defects_count: int = 0,
                    correct_count: int = 0, custom_fields: str = '', active: bool = True,
                    class_counts: Optional[list | dict] = None) -> bool:
        """
        Saves a result to the database.

        Args:
            location (str): The location of the result.
            total_count (int, optional): The total count. Defaults to 0.
            source_count (int, optional): The source count. Defaults to 0.
            defects_count (int, optional): The defects count. Defaults to 0.
            correct_count (int, optional): The correct count. Defaults to 0.
            custom_fields (str, optional): The custom fields. Defaults to ''.
            active (bool, optional): The active status. Defaults to True.
            class_counts (list | dict, optional): Per-class totals payload.

        Returns:
            bool: True if the result was saved successfully, False otherwise.
        """
        with self.__write_lock:
            session = self.create_session()
            try:
                active_records = session.query(CVCounter).filter_by(location=location, active=True).all()
                result = active_records[0] if active_records else None
                if len(active_records) > 1:
                    for stale in active_records[1:]:
                        stale.active = False

                class_counts_json = self._serialize_class_counts(class_counts)

                new_custom_fields = {}
                if custom_fields:
                    if isinstance(custom_fields, dict):
                        new_custom_fields = custom_fields
                    elif isinstance(custom_fields, str):
                        parsed_cf = self._parse_json(custom_fields, {})
                        new_custom_fields = parsed_cf if isinstance(parsed_cf, dict) else {}

                if result:
                    # Merge existing custom_fields
                    existing_custom_fields = self._parse_json(result.custom_fields, {})
                    if not isinstance(existing_custom_fields, dict):
                        existing_custom_fields = {}
                    if new_custom_fields:
                        existing_custom_fields.update(new_custom_fields)
                        custom_fields_to_save = json.dumps(existing_custom_fields)
                    elif existing_custom_fields:
                        custom_fields_to_save = json.dumps(existing_custom_fields)
                    else:
                        custom_fields_to_save = ''

                    # Updating an existing record
                    result.active = active
                    result.total_count = total_count
                    result.source_count = source_count
                    result.defects_count = defects_count
                    result.correct_count = correct_count
                    result.custom_fields = custom_fields_to_save
                    if class_counts_json is not None:
                        result.class_counts = class_counts_json
                    result.updated_at = datetime.now()
                else:
                    # Insert a new record
                    custom_fields_to_save = json.dumps(new_custom_fields) if new_custom_fields else ''
                    new_result = CVCounter(
                        active=active,
                        location=location,
                        total_count=total_count,
                        source_count=source_count,
                        defects_count=defects_count,
                        correct_count=correct_count,
                        custom_fields=custom_fields_to_save,
                        class_counts=class_counts_json,
                        created_at=datetime.now(),
                        updated_at=datetime.now()
                    )
                    session.add(new_result)
                session.commit()
                return True
            except SQLAlchemyError as error:
                session.rollback()
                self.__logger.error(str(error))
                self.__logger.log_exception()
                return False
            finally:
                session.close()

    def save_part_result(self, location: str, current_count: int = 0, total_count: int = 0, defects_count: int = 0,
                         correct_count: int = 0, by_class: Optional[list | dict] = None,
                         class_counts: Optional[list | dict] = None) -> bool:
        """
        Saves a part result to the database.

        Args:
            location (str): The location of the result.
            current_count (int, optional): The current count. Defaults to 0.
            total_count (int, optional): The total count. Defaults to 0.
            defects_count (int, optional): The defects count. Defaults to 0.
            correct_count (int, optional): The correct count. Defaults to 0.
            by_class (list | dict, optional): Per-class counts for this batch.
            class_counts (list | dict, optional): Session-level per-class totals.

        Returns:
            bool: True if the result was saved successfully, False otherwise.
        """
        with self.__write_lock:
            session = self.create_session()
            try:
                active_records = session.query(CVCounter).filter_by(location=location, active=True).all()
                result = active_records[0] if active_records else None
                if len(active_records) > 1:
                    for stale in active_records[1:]:
                        stale.active = False

                part_entry = {
                    'current': current_count,
                    'total': total_count,
                    'defects': defects_count,
                    'correct': correct_count,
                    'created_at': datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                }
                if by_class is not None:
                    part_entry['by_class'] = by_class
                class_counts_json = self._serialize_class_counts(class_counts)

                now = datetime.now()
                if result:
                    # Update existing active record with new part and current totals
                    parts = self._parse_json(result.parts, [])
                    if not isinstance(parts, list):
                        parts = []
                    parts = [p for p in parts if isinstance(p, dict)]
                    parts.append(part_entry)
                    parts = sorted(parts, key=lambda x: str(x.get('created_at', '')), reverse=False)
                    result.parts = json.dumps(parts)
                    result.total_count = total_count
                    result.source_count = total_count
                    result.defects_count = (result.defects_count or 0) + defects_count
                    result.correct_count = (result.correct_count or 0) + correct_count
                    if class_counts_json is not None:
                        result.class_counts = class_counts_json
                    result.updated_at = now
                else:
                    # Create a new active record seeded with the completed batch
                    new_result = CVCounter(
                        active=True,
                        location=location,
                        total_count=total_count,
                        source_count=total_count,
                        defects_count=defects_count,
                        correct_count=correct_count,
                        parts=json.dumps([part_entry]),
                        class_counts=class_counts_json,
                        created_at=now,
                        updated_at=now
                    )
                    session.add(new_result)
                session.commit()
                return True
            except SQLAlchemyError as error:
                session.rollback()
                self.__logger.error(str(error))
                self.__logger.log_exception()
                return False
            finally:
                session.close()

    def close_current_count(self, location: str, class_counts: Optional[list | dict] = None) -> bool:
        """
        Closes the current counter for the specified location.

        Args:
            location (str): The location of the counter to close.
            class_counts (list | dict, optional): Final per-class totals to persist.

        Returns:
            bool: True if the counter was closed successfully, False otherwise.
        """
        session = self.create_session()
        try:
            active_records = session.query(CVCounter).filter_by(location=location, active=True).all()
            if active_records:
                now = datetime.now()
                class_counts_json = self._serialize_class_counts(class_counts)
                for rec in active_records:
                    if class_counts_json is not None:
                        rec.class_counts = class_counts_json
                    rec.active = False
                    rec.updated_at = now
                session.commit()
                return True
            return False
        except SQLAlchemyError as error:
            session.rollback()
            self.__logger.error(str(error))
            return False
        finally:
            session.close()

    def get_current_count(self, key: str = '') -> CVCounter | None:
        """
        Returns the current counter for the given key.

        Args:
            key (str, optional): The key. Defaults to ''.

        Returns:
            CVCounter: The current counter.
        """
        session = self.create_session()
        try:
            result = session.query(CVCounter).filter_by(active=True, location=key).first()
            return result if result else None
        except SQLAlchemyError as error:
            self.__logger.error(str(error))
            return None
        finally:
            session.close()

    def get_count(self, rec_id: int) -> CVCounter | None:
        """
        Returns the count for the given id.

        Args:
            rec_id (int): The record id.

        Returns:
            CVCounter: The count.
        """
        session = self.create_session()
        try:
            result = session.query(CVCounter).filter_by(id=rec_id).first()
            return result if result else None
        except SQLAlchemyError as error:
            self.__logger.error(str(error))
            return None
        finally:
            session.close()

    def delete_count(self, rec_id: int) -> bool:
        """
        Deletes the counter record for the given id.

        Args:
            rec_id (int): The record id.

        Returns:
            bool: True if deleted successfully, False otherwise.
        """
        session = self.create_session()
        try:
            record = session.query(CVCounter).filter_by(id=rec_id).first()
            if not record:
                return False
            session.delete(record)
            session.commit()
            return True
        except SQLAlchemyError as error:
            session.rollback()
            self.__logger.error(f"Error deleting counter #{rec_id}: {str(error)}")
            return False
        finally:
            session.close()

    def get_adjacent_report_ids(self, report_id: int, location: str) -> tuple[Optional[int], Optional[int]]:
        """
        Returns previous and next report IDs for a location, or (None, None).
        
        Args:
            report_id (int): The current report ID.
            location (str): Detection location.

        Returns:
            tuple[Optional[int], Optional[int]]: (prev_report_id, next_report_id)
        """
        session = self.create_session()
        try:
            prev_row = session.query(CVCounter.id).filter(
                CVCounter.location == location,
                CVCounter.id < report_id
            ).order_by(CVCounter.id.desc()).first()

            next_row = session.query(CVCounter.id).filter(
                CVCounter.location == location,
                CVCounter.id > report_id
            ).order_by(CVCounter.id.asc()).first()

            prev_id = prev_row[0] if prev_row else None
            next_id = next_row[0] if next_row else None
            return prev_id, next_id
        except SQLAlchemyError as error:
            self.__logger.error(f"Error fetching adjacent report ids for #{report_id}: {error}")
            return None, None
        finally:
            session.close()

    def get_paginated(self, key: str = '', page: int = 1, per_page: int = 10) -> dict | None:
        """
        Returns all counters for the given key (or all counters if key is empty).

        Args:
            key (str, optional): The location key. If empty, paginates all locations. Defaults to ''.
            page (int, optional): The page number. Defaults to 1.
            per_page (int, optional): The number of records per page. Defaults to 10.

        Returns:
            dict | None: Dictionary with total, page, per_page, results, has_next, has_prev.
        """
        page = max(1, int(page))
        per_page = max(1, int(per_page))
        session = self.create_session()
        try:
            query = session.query(CVCounter)
            if key:
                query = query.filter_by(location=key)
            query = query.order_by(CVCounter.created_at.desc())

            total = query.count()  # Getting the total number of records
            results = query.offset((page - 1) * per_page).limit(per_page).all()  # Applying offset and limit

            return {
                'total': total,
                'page': page,
                'per_page': per_page,
                'results': results,
                'has_next': page * per_page < total,  # Checking if there is a next page
                'has_prev': page > 1  # Checking if there is a previous page
            }
        except SQLAlchemyError as error:
            self.__logger.error(f"Error retrieving counters for key '{key}': {str(error)}")
            return None  # Return None on error
        finally:
            session.close()

    def get_location_summary(self, key: str = '') -> dict:
        """
        Calculates aggregated all-time metrics for a given location.

        Args:
            key (str, optional): The location key. Defaults to ''.

        Returns:
            dict: Aggregated metrics (total_sessions, total_objects, total_defects, total_correct, total_source, defect_rate).
        """
        session = self.create_session()
        try:
            row = session.query(
                func.count(CVCounter.id),
                func.coalesce(func.sum(CVCounter.total_count), 0),
                func.coalesce(func.sum(CVCounter.defects_count), 0),
                func.coalesce(func.sum(CVCounter.correct_count), 0),
                func.coalesce(func.sum(CVCounter.source_count), 0),
            ).filter_by(location=key).one()

            total_sessions = int(row[0] or 0)
            total_objects = int(row[1] or 0)
            total_defects = int(row[2] or 0)
            total_correct = int(row[3] or 0)
            total_source = int(row[4] or 0)
            defect_rate = round((total_defects / total_objects * 100), 1) if total_objects > 0 else 0.0

            return {
                'total_sessions': total_sessions,
                'total_objects': total_objects,
                'total_defects': total_defects,
                'total_correct': total_correct,
                'total_source': total_source,
                'defect_rate': defect_rate,
            }
        except SQLAlchemyError as error:
            self.__logger.error(f"Error retrieving summary for key '{key}': {str(error)}")
            return {
                'total_sessions': 0,
                'total_objects': 0,
                'total_defects': 0,
                'total_correct': 0,
                'total_source': 0,
                'defect_rate': 0.0,
            }
        finally:
            session.close()

    def get_session_counts_by_location(self) -> dict[str, int]:
        """
        Returns a mapping of location -> total saved session count in a single query.

        Returns:
            dict[str, int]: Map of location to number of sessions.
        """
        session = self.create_session()
        try:
            rows = session.query(
                CVCounter.location,
                func.count(CVCounter.id)
            ).group_by(CVCounter.location).all()
            return {str(loc): int(cnt) for loc, cnt in rows}
        except SQLAlchemyError as error:
            self.__logger.error(f"Error retrieving session counts by location: {error}")
            return {}
        finally:
            session.close()

    def close(self) -> None:
        """
        Closes all database connections and releases resources.
        
        This method should be called when the application is shutting down
        to properly close all database connections.
        
        Returns:
            None
        """
        try:
            if hasattr(self, '_DatabaseManager__engine'):
                self.__engine.dispose()
                self.__logger.info("Database connections closed successfully")
        except Exception as e:
            self.__logger.error(f"Error closing database connections: {e}")
