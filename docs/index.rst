fibo-table documentation
========================

fibo-table is a single-page Streamlit application for assigning TDT streams,
channels, and epocs to fiber photometry roles. Its pandas assignment table has
one row per subject/site/session within a block, with a required experimental
signal and optional control signals and labeled timebases.

Start with :doc:`getting_started`, then follow :doc:`user_guide` to configure a
recording. :doc:`data_model` describes the role definitions and CSV fields, and
:doc:`api` documents the Python functions used by the app.

The app reads recording metadata and saves assignment settings. Waveform
validation and signal processing are outside its current implementation.

.. toctree::
   :maxdepth: 2
   :caption: Contents

   getting_started
   user_guide
   data_model
   development
   api

Indices
-------

* :ref:`genindex`
* :ref:`modindex`
* :ref:`search`
